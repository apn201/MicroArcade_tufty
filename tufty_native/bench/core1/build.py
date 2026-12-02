"""Build the core 1 job blob with zig: python build.py -> core1.bin, core1.json

The blob must be position independent: it is copied into a bytearray on the
badge and run from wherever that lands.  The build refuses output that has
writable data or any section other than .text.
"""

import json
import os
import subprocess
import sys

from elftools.elf.elffile import ELFFile

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    elf = os.path.join(HERE, "core1.elf")
    cmd = ["zig", "cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m33",
           "-Os", "-ffreestanding", "-fno-builtin", "-nostdlib", "-fno-jump-tables",
           "-fno-pic", "-mno-unaligned-access", "-Wall",
           "-Wl,-T," + os.path.join(HERE, "link.ld"), "-Wl,--build-id=none",
           "-o", elf, os.path.join(HERE, "entry.S"), os.path.join(HERE, "core1.c")]
    subprocess.run(cmd, check=True)
    with open(elf, "rb") as f:
        e = ELFFile(f)
        alloc = [s for s in e.iter_sections() if s["sh_flags"] & 2 and s["sh_size"]]
        names = [s.name for s in alloc]
        if names != [".text"]:
            sys.exit("unexpected allocated sections: %s" % names)
        text = e.get_section_by_name(".text")
        blob = text.data()
    # zig strips the symbol table, so the parameter slot is found by its
    # placeholder value
    marker = (0xC1A55E77).to_bytes(4, "little")
    if blob.count(marker) != 1:
        sys.exit("parameter placeholder not found exactly once")
    info = {"size": len(blob), "params_ptr": blob.index(marker), "entry": 0}
    with open(os.path.join(HERE, "core1.bin"), "wb") as f:
        f.write(blob)
    with open(os.path.join(HERE, "core1.json"), "w") as f:
        json.dump(info, f)
    print(info)


if __name__ == "__main__":
    main()
