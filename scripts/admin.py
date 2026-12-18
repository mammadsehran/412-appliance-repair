#!/usr/bin/env python3
"""Owner recovery tool (run from a PythonAnywhere Bash console).
  python scripts/admin.py list
  python scripts/admin.py reset-password you@example.com
  python scripts/admin.py reset-2fa you@example.com
  python scripts/admin.py unlock you@example.com
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config, security as sec  # noqa: E402,F401
from app.db import init_db, standalone  # noqa: E402


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    init_db()
    db = standalone()
    cmd = sys.argv[1]
    if cmd == 'list':
        for u in db.all('SELECT u.email,u.name,r.name AS role,u.disabled,u.totp_enabled,u.locked_until FROM users u JOIN roles r ON r.id=u.role_id ORDER BY u.id'):
            print('%-34s %-18s %-11s %s%s' % (u['email'], u['name'], u['role'], '2FA on' if u['totp_enabled'] else '2FA OFF',
                                              '  DISABLED' if u['disabled'] else ''))
        return 0
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    email = sys.argv[2].strip().lower()
    u = db.one('SELECT * FROM users WHERE email=?', email)
    if not u:
        print('No such user:', email)
        return 1
    if cmd == 'reset-password':
        pw = sec.random_password()
        db.run('UPDATE users SET password_hash=?, must_change_password=1, failed_attempts=0, locked_until=0 WHERE id=?', sec.hash_password(pw), u['id'])
        db.run('DELETE FROM sessions WHERE user_id=?', u['id'])
        db.run("INSERT INTO audit_log (action,target,detail) VALUES ('user.password_reset',?,'via console')", email)
        print('New temporary password for %s: %s\n(you must change it at next login)' % (email, pw))
    elif cmd == 'reset-2fa':
        db.run('UPDATE users SET totp_secret=NULL, totp_enabled=0, totp_last_step=0 WHERE id=?', u['id'])
        db.run('DELETE FROM sessions WHERE user_id=?', u['id'])
        db.run("INSERT INTO audit_log (action,target,detail) VALUES ('user.2fa_reset',?,'via console')", email)
        print('2FA reset for', email, '- set it up again at next login.')
    elif cmd == 'unlock':
        db.run('UPDATE users SET failed_attempts=0, locked_until=0 WHERE id=?', u['id'])
        print('Unlocked', email)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
