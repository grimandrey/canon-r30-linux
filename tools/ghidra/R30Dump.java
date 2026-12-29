//Dumps decompiled C for every function plus every RTTI vftable (slot by slot).
//Usage (headless): -postScript R30Dump.java <outDir>
//@category R30
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.address.*;
import ghidra.program.model.mem.*;
import java.io.*;

public class R30Dump extends GhidraScript {
    @Override
    public void run() throws Exception {
        String outDir = getScriptArgs()[0];
        String base = currentProgram.getName();
        Memory mem = currentProgram.getMemory();
        Listing listing = currentProgram.getListing();
        FunctionManager fm = currentProgram.getFunctionManager();
        SymbolTable st = currentProgram.getSymbolTable();

        try (PrintWriter vw = new PrintWriter(new FileWriter(outDir + "/" + base + "_vtables.txt"))) {
            SymbolIterator it = st.getAllSymbols(true);
            while (it.hasNext()) {
                Symbol s = it.next();
                if (!s.getName().contains("vftable")) continue;
                Address a = s.getAddress();
                vw.println("== " + s.getName(true) + " @ " + a);
                for (int i = 0; i < 400; i++) {
                    Address slot = a.add(i * 4L);
                    if (i > 0) {
                        Symbol ps = st.getPrimarySymbol(slot);
                        if (ps != null && ps.getSource() != SourceType.DEFAULT) break; // next vtable / RTTI meta
                    }
                    long ptr;
                    try { ptr = mem.getInt(slot) & 0xffffffffL; } catch (Exception e) { break; }
                    Address t;
                    try { t = a.getNewAddress(ptr); } catch (Exception e) { break; }
                    Function f = fm.getFunctionAt(t);
                    if (f == null && (!mem.contains(t) || listing.getInstructionAt(t) == null)) break;
                    vw.printf("  +0x%03x [%3d] %s %s%n", i * 4, i, t, f != null ? f.getName(true) : "(code, no func)");
                }
            }
        }

        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        try (PrintWriter dw = new PrintWriter(new FileWriter(outDir + "/" + base + "_decompiled.txt"))) {
            FunctionIterator fi = fm.getFunctions(true);
            while (fi.hasNext() && !monitor.isCancelled()) {
                Function f = fi.next();
                dw.println("// ===== " + f.getName(true) + " @ " + f.getEntryPoint());
                DecompileResults r = di.decompileFunction(f, 60, monitor);
                if (r != null && r.decompileCompleted()) dw.println(r.getDecompiledFunction().getC());
                else dw.println("// decompile failed");
            }
        }
        di.dispose();
    }
}
