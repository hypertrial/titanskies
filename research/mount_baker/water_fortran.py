"""Build disposable stock and instrumented versions of the same NCAR snow routine."""

import hashlib
import os
import subprocess
from pathlib import Path

from .water_proof import cap_lines

SOURCE_SHA256 = "1e84c5867b3b7b5b031283e2eef76722bd9067020697a2cc271b2f8631421205"
DRIVER = Path(__file__).parent / "sources/baker-rerun/model/experiment.f90"


def instrument(source: str) -> str:
    first, last = cap_lines(source)
    lines = source.splitlines(keepends=True)
    # Transfer the raw bits; decimal formatting could conceal a one-ULP error.
    for index, label in [(last + 1, "OUT"), (first, "IN")]:
        lines.insert(
            index,
            f"""   write(*,'(A,I4,*(1X,Z8.8))') '{label}',isnow, &
      transfer([sneqv,parameters%swe_limit,dt,dzsnso(0),snoflow,snice(-2:0),snliq(-2:0)],[0])
""",
        )
    return "".join(lines)


def build(source_file: Path, work: Path) -> tuple[Path, Path]:
    data = source_file.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise ValueError("Expected unmodified NCAR module_sf_noahmplsm.F at the reviewed revision")
    source = data.decode().replace("private ::       SNOWWATER", "public :: SNOWWATER")
    # Keep the study initialization and mode-2 call. Remove unrelated groundwater
    # linkage and read the cap once per case instead of recompiling every arm.
    driver = DRIVER.read_text().replace("use module_GW_baseflow\n", "")
    driver = driver.split(" else if(mode==3)then")[0] + " endif\nenddo\nend program\n"
    driver = driver.replace("if(mode==1)then", "if(mode==1)then\n read(*,*) p%swe_limit")
    driver = driver.replace(
        " write(*,*) swe,flow",
        """ if (p1/=0 .or. p2/=0) error stop "Unexpected ponding"
 write(*,*) swe,flow""",
    )
    (work / "experiment.f90").write_text(driver)
    fc = os.environ.get("FC", "gfortran")
    flags = ["-O2", "-ffree-line-length-none", "-DWRF_HYDRO", "-fallow-argument-mismatch", "-fPIC"]
    lib = os.environ.get("FC_LIB_DIR")
    linker = [os.environ.get("CC", "clang"), "-L" + lib, "-Wl,-rpath," + lib] if lib else [fc]
    version = subprocess.check_output([fc, "--version"], text=True).splitlines()[0]
    print(version, *flags)
    for name, text in [("stock", source), ("trace", instrument(source))]:
        (work / "physics.F90").write_text(text)
        subprocess.run([fc, *flags, "-c", "physics.F90", "experiment.f90"], cwd=work, check=True)
        subprocess.run([*linker, "physics.o", "experiment.o", "-lgfortran", "-o", name], cwd=work, check=True)
    return work / "stock", work / "trace"


def execute(binary: Path, commands: str) -> list[str]:
    return subprocess.run([str(binary)], input=commands, capture_output=True, check=True, text=True, timeout=120).stdout.splitlines()
