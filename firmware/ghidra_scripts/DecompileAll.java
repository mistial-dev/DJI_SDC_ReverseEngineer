// Decompile every function of the current program to <outdir>/<program>.c, with each function's address,
// the strings it references and its callers listed in a header comment. Arg 0: output directory.
//@category DJI
import java.io.File;
import java.io.PrintWriter;
import java.util.TreeSet;

import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.data.StringDataInstance;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.symbol.Reference;

public class DecompileAll extends GhidraScript {
	@Override
	public void run() throws Exception {
		String[] args = getScriptArgs();
		File dir = new File(args.length > 0 ? args[0] : ".");
		dir.mkdirs();
		// Handlers reached only through dispatch tables are not found by auto-analysis: every aligned word
		// that is an odd (Thumb) pointer to bytes that are neither code nor defined data becomes a function.
		ghidra.program.model.mem.Memory mem = currentProgram.getMemory();
		Address lo = mem.getMinAddress(), hi = mem.getMaxAddress();
		int made = 0;
		for (Address a = lo; a.compareTo(hi.subtract(4)) < 0; a = a.add(4)) {
			long v = mem.getInt(a) & 0xffffffffL;
			if ((v & 1) == 0 || v - 1 < lo.getOffset() || v - 1 > hi.getOffset() - 4) {
				continue;
			}
			Address t = lo.getNewAddress(v - 1);
			if (getInstructionContaining(t) != null || getDataContaining(t) != null ||
				getInstructionContaining(a) != null) {
				continue;
			}
			int op = mem.getShort(t) & 0xffff;
			boolean prologue = (op & 0xff00) == 0xb500 || op == 0xe92d || (op & 0xff00) == 0xb400;
			if (!prologue) {
				continue;
			}
			new ghidra.app.cmd.disassemble.ArmDisassembleCommand(t, null, true).applyTo(currentProgram, monitor);
			if (getInstructionAt(t) != null && createFunction(t, null) != null) {
				made++;
			}
		}
		println("DecompileAll: created " + made + " table-referenced functions");
		analyzeChanges(currentProgram);
		DecompInterface dec = new DecompInterface();
		dec.openProgram(currentProgram);
		int n = 0;
		try (PrintWriter out = new PrintWriter(new File(dir, currentProgram.getName() + ".c"), "UTF-8")) {
			for (Function f : currentProgram.getFunctionManager().getFunctions(true)) {
				if (monitor.isCancelled()) {
					break;
				}
				TreeSet<String> strs = new TreeSet<>();
				for (Instruction ins : currentProgram.getListing().getInstructions(f.getBody(), true)) {
					for (Reference r : ins.getReferencesFrom()) {
						collect(r.getToAddress(), strs, 0);
					}
				}
				TreeSet<String> callers = new TreeSet<>();
				for (Reference r : getReferencesTo(f.getEntryPoint())) {
					Function c = getFunctionContaining(r.getFromAddress());
					callers.add(c != null ? c.getName() : "data@" + r.getFromAddress());
				}
				out.println("// ===== " + f.getName() + " @ " + f.getEntryPoint() + " size=" + f.getBody().getNumAddresses());
				out.println("// callers: " + callers);
				for (String s : strs) {
					out.println("// str: " + s);
				}
				DecompileResults res = dec.decompileFunction(f, 60, monitor);
				if (res != null && res.decompileCompleted()) {
					out.println(res.getDecompiledFunction().getC());
				}
				else {
					out.println("// decompile failed");
				}
				n++;
			}
		}
		println("DecompileAll: " + n + " functions -> " + dir);
	}

	private void collect(Address a, TreeSet<String> strs, int depth) throws Exception {
		if (a == null || !a.isMemoryAddress() || depth > 1) {
			return;
		}
		Data d = getDataAt(a);
		if (d == null) {
			return;
		}
		if (d.hasStringValue()) {
			strs.add(a + " " + StringDataInstance.getStringDataInstance(d).getStringValue());
		}
		else if (d.isPointer() && d.getValue() instanceof Address) {
			collect((Address) d.getValue(), strs, depth + 1);
		}
	}
}
