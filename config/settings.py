"""Global project settings and path resolution."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_DATA_DIR = PROJECT_ROOT / 'data'
DEFAULT_INPUT_DIR = DEFAULT_DATA_DIR / 'input'
DEFAULT_OUTPUT_DIR = DEFAULT_DATA_DIR / 'output'
DEFAULT_TEST_DIR = PROJECT_ROOT / 'tests'
DEFAULT_REWRITE_DIR = DEFAULT_OUTPUT_DIR / 'rewrite_logs'

LEVEL_ORDER = {
    'NOT_DETECTED': -1,
    'LOW': 0,
    'LIGHT': 1,
    'MEDIUM': 2,
    'HIGH': 3,
}
