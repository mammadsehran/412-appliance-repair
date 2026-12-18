"""First run: create the Owner account. The password is printed ONCE (or taken from
ADMIN_INITIAL_PASSWORD) and the user is forced to change it and enrol 2FA at first login."""
import os

from . import security as sec
from .db import standalone


def ensure_owner():
    db = standalone()
    try:
        if db.val('SELECT COUNT(*) FROM users') > 0:
            return
        email = os.environ.get('ADMIN_EMAIL', 'owner@412appliancerepair.com').strip().lower()
        provided = os.environ.get('ADMIN_INITIAL_PASSWORD')
        use_provided = bool(provided) and not sec.password_problems(provided, email)
        password = provided if use_provided else sec.random_password()
        role = db.one("SELECT id FROM roles WHERE name='Owner'")
        db.run('INSERT INTO users (email,name,password_hash,role_id,must_change_password) VALUES (?,?,?,?,1)',
               email, 'Owner', sec.hash_password(password), role['id'])
        db.run("INSERT INTO audit_log (action,target) VALUES ('bootstrap.owner_created', ?)", email)
        line = '=' * 64
        pw_line = '(the value of ADMIN_INITIAL_PASSWORD)' if use_provided else password
        msg = ('\n%s\n  ADMIN ACCOUNT CREATED (shown once - save it now)\n  Email:    %s\n  Password: %s\n'
               '  You must change the password and set up 2FA at first login.\n%s\n') % (line, email, pw_line, line)
        print(msg, flush=True)
        # Also write to a file the owner can read once and delete (PythonAnywhere hides stdout).
        from . import config
        path = os.path.join(os.path.dirname(config.DB_PATH), 'FIRST-LOGIN.txt')
        try:
            with open(path, 'w') as fh:
                fh.write(msg + '\nDELETE THIS FILE after you sign in.\n')
            os.chmod(path, 0o600)
        except OSError:
            pass
    finally:
        db.con.close()
