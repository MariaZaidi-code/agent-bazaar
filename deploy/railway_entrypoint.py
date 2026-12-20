"""Container entrypoint that makes the mounted data volume writable for appuser."""

from __future__ import annotations

import os
import pwd
import sys


def main() -> None:
    if os.geteuid() == 0:
        data_dir = os.environ.get("AB_RUNTIME_DIR", "/data")
        try:
            user = pwd.getpwnam("appuser")
        except KeyError:
            user = None
        if user is not None:
            os.makedirs(data_dir, exist_ok=True)
            paths = [data_dir]
            for root, dirs, files in os.walk(data_dir):
                paths.extend(os.path.join(root, name) for name in dirs)
                paths.extend(os.path.join(root, name) for name in files)
            for path in paths:
                try:
                    os.chown(path, user.pw_uid, user.pw_gid)
                except OSError:
                    pass
            os.setgroups([])
            os.setgid(user.pw_gid)
            os.setuid(user.pw_uid)
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
