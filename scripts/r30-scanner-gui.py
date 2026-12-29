#!/usr/bin/env python3
"""Canon R30 Scanner - small GTK window around r30-scan-pdf (native Linux driver)."""
import getpass, os, shutil, signal, subprocess, threading, time
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib

SCAN = os.path.join(os.path.dirname(os.path.realpath(__file__)), "r30-scan-pdf")
DEFAULT_DIR = os.path.expanduser("~/Documents/Scans")

MODES = [("Black & White", "--bw"), ("Grayscale", "--gray"), ("Color", "--color")]
QUALITY = [("High (400 dpi)", "400"), ("Best (600 dpi, slower)", "600"),
           ("Standard (300 dpi)", "300"), ("Draft (200 dpi)", "200")]
SIDES = [("Both sides, skip blank pages", []),
         ("Both sides, keep blank pages", ["--keep-blank"]),
         ("Front side only", ["--simplex"])]


def scanner_present():
    """The R30 shows up as a FAT drive labelled ONTOUCHLITE (same search as r30-env.sh)."""
    user = getpass.getuser()
    dirs = [os.environ.get("R30_VOL", ""), f"/media/{user}/ONTOUCHLITE",
            f"/run/media/{user}/ONTOUCHLITE"]
    try:
        dirs += subprocess.run(["findmnt", "-rn", "-S", "LABEL=ONTOUCHLITE", "-o", "TARGET"],
                               capture_output=True, text=True, timeout=5).stdout.split()
    except (OSError, subprocess.SubprocessError):
        pass
    return any(d and os.path.exists(os.path.join(d, "transfer.dat")) for d in dirs)


class Win(Gtk.Window):
    def __init__(self):
        super().__init__(title="Canon R30 Scanner")
        self.set_border_width(14)
        self.set_resizable(False)
        self.proc = None
        self.last_pdf = None

        g = Gtk.Grid(column_spacing=10, row_spacing=8)
        self.add(g)

        def combo(items, row, label):
            g.attach(Gtk.Label(label=label, xalign=1), 0, row, 1, 1)
            c = Gtk.ComboBoxText()
            for name, _ in items:
                c.append_text(name)
            c.set_active(0)
            g.attach(c, 1, row, 2, 1)
            return c

        self.mode = combo(MODES, 0, "Color mode")
        self.quality = combo(QUALITY, 1, "Quality")
        self.sides = combo(SIDES, 2, "Sides")

        g.attach(Gtk.Label(label="Save in", xalign=1), 0, 3, 1, 1)
        self.folder = Gtk.FileChooserButton(title="Save scans in",
                                            action=Gtk.FileChooserAction.SELECT_FOLDER)
        os.makedirs(DEFAULT_DIR, exist_ok=True)
        self.folder.set_filename(DEFAULT_DIR)
        g.attach(self.folder, 1, 3, 2, 1)

        g.attach(Gtk.Label(label="File name", xalign=1), 0, 4, 1, 1)
        self.name = Gtk.Entry(placeholder_text="leave empty for scan_<date>_<time>")
        self.name.set_width_chars(32)
        g.attach(self.name, 1, 4, 2, 1)

        self.open_after = Gtk.CheckButton(label="Open the PDF when done")
        self.open_after.set_active(True)
        g.attach(self.open_after, 1, 5, 2, 1)

        self.ocr = Gtk.CheckButton(label="Make the PDF searchable (OCR)")
        has_tess = shutil.which("tesseract") is not None
        self.ocr.set_active(has_tess)
        self.ocr.set_sensitive(has_tess)
        self.ocr.set_tooltip_text("Adds a hidden text layer with Tesseract OCR." if has_tess else
                                  "Install tesseract-ocr to enable this.")
        g.attach(self.ocr, 1, 6, 2, 1)

        self.status = Gtk.Label(label="Load pages in the feeder, then press Scan.", xalign=0)
        self.status.set_line_wrap(True)
        self.status.set_max_width_chars(48)
        g.attach(self.status, 0, 7, 3, 1)
        self.bar = Gtk.ProgressBar()
        g.attach(self.bar, 0, 8, 3, 1)

        box = Gtk.Box(spacing=8)
        self.btn_open = Gtk.Button(label="Open last PDF")
        self.btn_open.set_sensitive(False)
        self.btn_open.connect("clicked", lambda *_: self.open_pdf())
        self.btn_cancel = Gtk.Button(label="Cancel")
        self.btn_cancel.set_sensitive(False)
        self.btn_cancel.connect("clicked", self.on_cancel)
        self.btn_scan = Gtk.Button(label="Scan")
        self.btn_scan.get_style_context().add_class("suggested-action")
        self.btn_scan.connect("clicked", self.on_scan)
        box.pack_start(self.btn_open, False, False, 0)
        box.pack_end(self.btn_scan, False, False, 0)
        box.pack_end(self.btn_cancel, False, False, 0)
        g.attach(box, 0, 9, 3, 1)

        self.connect("destroy", self.on_quit)

    # ---- scanning
    def out_path(self):
        name = self.name.get_text().strip() or time.strftime("scan_%Y-%m-%d_%H%M%S")
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        folder = self.folder.get_filename() or DEFAULT_DIR
        path = os.path.join(folder, name)
        if os.path.exists(path):
            base = path[:-4]
            i = 2
            while os.path.exists(f"{base}_{i}.pdf"):
                i += 1
            path = f"{base}_{i}.pdf"
        return path

    def on_scan(self, *_):
        if not scanner_present():
            self.set_status("Scanner not found. Is it plugged in and switched on?")
            return
        args = [SCAN, MODES[self.mode.get_active()][1],
                "--dpi", QUALITY[self.quality.get_active()][1],
                *SIDES[self.sides.get_active()][1]]
        if self.ocr.get_active():
            args.append("--ocr")
        args.append(self.out_path())
        self.saved = None
        self.notes = []
        self.pages = 0
        self.errors = []
        self.busy(True)
        self.set_status("Scanning...")
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, bufsize=1, start_new_session=True)
        threading.Thread(target=self.reader, daemon=True).start()
        GLib.timeout_add(120, self.pulse)

    def reader(self):
        for line in self.proc.stdout:
            GLib.idle_add(self.on_line, line.strip())
        rc = self.proc.wait()
        GLib.idle_add(self.on_done, rc)

    def on_line(self, line):
        if line.startswith("Scanned page"):
            self.pages += 1
            self.set_status(f"Scanning... {self.pages} page(s) so far")
        elif line.startswith("Saved") and " to " in line:
            self.saved = line.split(" to ", 1)[1]
        elif "out of documents" in line or line.startswith("Batch terminated"):
            if self.pages:
                self.set_status(f"Making PDF from {self.pages} page(s)...")
        elif line and not line.startswith("Scanning:"):
            self.errors.append(line)

    def pulse(self):
        if self.proc is None:
            self.bar.set_fraction(0)
            return False
        self.bar.pulse()
        return True

    def on_done(self, rc):
        cancelled = getattr(self, "cancelled", False)
        self.proc = None
        self.cancelled = False
        self.busy(False)
        if cancelled:
            msg = "Cancelled."
            if self.saved and os.path.exists(self.saved):
                self.last_pdf = self.saved
                self.btn_open.set_sensitive(True)
                msg += f" Pages scanned before cancelling were saved to {self.saved}"
            self.set_status(msg + " If paper is stuck, open the scanner and remove it.")
        elif rc == 0 and self.saved and os.path.exists(self.saved):
            self.last_pdf = self.saved
            self.btn_open.set_sensitive(True)
            msg = f"Saved {self.pages} page(s) to {self.saved}"
            if self.notes:
                msg += "\nNote: " + "; ".join(self.notes)
            self.set_status(msg)
            self.name.set_text("")
            if self.open_after.get_active():
                self.open_pdf()
        elif any("feeder empty" in e or "out of documents" in e for e in self.errors) and not self.pages:
            self.set_status("The feeder is empty. Load pages and press Scan.")
        else:
            msg = "; ".join(self.errors[-3:]) or f"exit code {rc}"
            self.set_status(f"Scan failed: {msg}")

    def on_cancel(self, *_):
        if self.proc:
            self.cancelled = True
            try:
                os.killpg(self.proc.pid, signal.SIGINT)
            except ProcessLookupError:
                pass

    # ---- helpers
    def busy(self, on):
        for w in (self.btn_scan, self.mode, self.quality, self.sides, self.folder, self.name):
            w.set_sensitive(not on)
        self.btn_cancel.set_sensitive(on)

    def set_status(self, text):
        self.status.set_text(text)

    def open_pdf(self):
        if self.last_pdf:
            subprocess.Popen(["xdg-open", self.last_pdf], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def on_quit(self, *_):
        if self.proc:
            self.on_cancel()
        Gtk.main_quit()


if __name__ == "__main__":
    w = Win()
    w.show_all()
    Gtk.main()
