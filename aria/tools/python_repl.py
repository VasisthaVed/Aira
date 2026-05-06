import sys
import threading
from io import StringIO

_EXEC_TIMEOUT_SECONDS = 10

def execute_python(code: str) -> str:
    """Executes Python code in an isolated namespace and returns stdout + stderr."""
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    stdout_capture = StringIO()
    stderr_capture = StringIO()
    result_container = [""]
    exception_container = [None]

    def _run():
        sys.stdout = stdout_capture
        sys.stderr = stderr_capture
        try:
            exec(code, {})
            result_container[0] = stdout_capture.getvalue()
        except Exception as e:
            exception_container[0] = e
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    thread.join(timeout=_EXEC_TIMEOUT_SECONDS)

    if thread.is_alive():
        sys.stdout = old_stdout
        sys.stderr = old_stderr
        return f"Error: Execution timed out after {_EXEC_TIMEOUT_SECONDS}s."

    if exception_container[0]:
        err_output = stderr_capture.getvalue()
        return f"Error: {exception_container[0]}" + (f"\n{err_output}" if err_output else "")

    output = result_container[0]
    err_output = stderr_capture.getvalue()
    if err_output:
        output += f"\n[stderr]: {err_output}"
    return output or "(no output)"
