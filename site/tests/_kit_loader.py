"""Load a generated test module without adding it to sys.path or sys.modules."""

from importlib.util import module_from_spec, spec_from_file_location


def load_test_module(path):
    # Tracebacks for the deliberately failing tests need a real module
    # loader. run_path leaves __spec__ unset for a standalone Python file.
    spec = spec_from_file_location(path.stem, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load generated test {path.name}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
