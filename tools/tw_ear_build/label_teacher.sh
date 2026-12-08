#!/bin/bash
# P: the folder with label_teacher.py. Default: the folder this script is in. Override: TW_BUILD_SCRIPTS=/path
P="${TW_BUILD_SCRIPTS:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
. /root/planb/venv/bin/activate
SP=$(python -c "import site;print(site.getsitepackages()[0])")
export LD_LIBRARY_PATH=$SP/nvidia/cublas/lib:$SP/nvidia/cudnn/lib:$LD_LIBRARY_PATH
python "$P/label_teacher.py"
