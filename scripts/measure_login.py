"""Manual login timing with the real production KDF; no pytest or real register data.

Run from the repository: python -m scripts.measure_login
"""
import platform
import statistics
import tempfile
import time
from pathlib import Path

from radriskmap.db import Database
from radriskmap.secure import SCRYPT_N, SecureStore
from radriskmap import login_state


def main():
    with tempfile.TemporaryDirectory(prefix="rrm-login-benchmark-") as folder:
        login_state.state_root = lambda: Path(folder) / "auth-state"
        path = Path(folder) / "fictional.rrm"
        store, con, _ = SecureStore.create(path, "benchmark", "Fictional benchmark", "benchmark pass 2026")
        Database(con=con, on_change=store.save).log("benchmark")
        con.close()
        samples = []
        for _ in range(5):
            store = SecureStore.read(path)
            start = time.perf_counter()
            opened, _ = store.login("benchmark", "benchmark pass 2026")
            samples.append(time.perf_counter() - start)
            opened.close()
        print(f"Python {platform.python_version()} / {platform.platform()}")
        print(f"scrypt N={SCRYPT_N}, r=8, p=1; five successful logins")
        print("Seconds: " + ", ".join(f"{sample:.4f}" for sample in samples))
        print(f"Median: {statistics.median(samples):.4f} s")


if __name__ == "__main__":
    main()
