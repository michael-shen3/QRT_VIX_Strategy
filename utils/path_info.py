from os.path import dirname, abspath
from pathlib import Path

root_path = dirname(dirname(abspath(__file__)))
config_path = Path(root_path, 'config')
core_path = Path(root_path, "algo")
data_path = Path(root_path, 'data')
out_path = Path(root_path, 'out')
util_path = Path(root_path, "utils")

log_path = Path(root_path, 'log')

###############
# CONFIG PATH #
###############

#############
# DATA PATH #
#############
data_path.mkdir(exist_ok=True)

###############
# RESULT PATH #
###############

