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
		// DUML v1 dispatch tables: runs of {u8 set, u8 id, u16 0, handler, handler}. Their targets become
		// functions whatever the first instruction is.
		for (Address a = lo; a.compareTo(hi.subtract(40)) < 0; a = a.add(4)) {
			int n = 0;
			while (a.add(n * 12L + 12).compareTo(hi) < 0 && isEntry(mem, a.add(n * 12L), lo, hi)) {
				n++;
			}
			if (n < 3) {
				continue;
			}
			for (int i = 0; i < n; i++) {
				for (int k = 4; k <= 8; k += 4) {
					long v = mem.getInt(a.add(i * 12L + k)) & 0xffffffffL;
					if (v == 0) {
						continue;
					}
					Address t = lo.getNewAddress(v - 1);
					if (getFunctionAt(t) != null || getDataContaining(t) != null) {
						continue;
					}
					if (getInstructionAt(t) == null) {
						new ghidra.app.cmd.disassemble.ArmDisassembleCommand(t, null, true).applyTo(currentProgram, monitor);
					}
					if (getInstructionAt(t) != null && createFunction(t, null) != null) {
						made++;
					}
				}
			}
			a = a.add(n * 12L - 4);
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

	private boolean isEntry(ghidra.program.model.mem.Memory mem, Address a, Address lo, Address hi) throws Exception {
		if ((mem.getShort(a.add(2)) & 0xffff) != 0) {
			return false;
		}
		long f1 = mem.getInt(a.add(4)) & 0xffffffffL, f2 = mem.getInt(a.add(8)) & 0xffffffffL;
		if (f1 == 0 && f2 == 0) {
			return false;
		}
		for (long f : new long[] { f1, f2 }) {
			if (f != 0 && ((f & 1) == 0 || f < lo.getOffset() || f > hi.getOffset())) {
				return false;
			}
		}
		return true;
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
