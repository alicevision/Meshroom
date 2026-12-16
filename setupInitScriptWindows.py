import os
import subprocess
import sys
import zipimport

FILE_NAME = sys.executable
DIR_NAME = os.path.dirname(sys.executable)

paths = os.environ.get("ALICEVISION_LIBPATH", "").split(os.pathsep)
if DIR_NAME not in paths:
    paths.insert(0, DIR_NAME)
    paths.insert(0, os.path.join(DIR_NAME, "lib"))
    paths.insert(0, os.path.join(DIR_NAME, "aliceVision", "lib"))
    paths.insert(0, os.path.join(DIR_NAME, "aliceVision", "bin"))

    os.environ["ALICEVISION_LIBPATH"] = os.pathsep.join(paths)
    pythonPaths = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    os.environ["PYTHONPATH"] = os.pathsep.join([os.path.join(DIR_NAME, "aliceVision", "lib", "python"),
                                                os.path.join(DIR_NAME, "aliceVision", "lib", "python3.11", "site-packages")] + pythonPaths)
    sys.exit(subprocess.call([sys.executable] + sys.argv[1:]))

sys.frozen = True
sys.path = sys.path[:5]

def run(*args):
    m = __import__("__main__")
    importer = zipimport.zipimporter(DIR_NAME + "/lib/library.zip")
    if len(args) == 0:
        name, ext = os.path.splitext(os.path.basename(os.path.normcase(FILE_NAME)))
        moduleName = "%s__main__" % name
    else:
        moduleName = args[0]
    pythonPaths = os.getenv("PYTHONPATH", "").split(os.pathsep)
    for p in pythonPaths:
        sys.path.append(p)
    code = importer.get_code(moduleName)
    exec(code, m.__dict__)
