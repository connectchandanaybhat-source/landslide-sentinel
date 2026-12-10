"""Small account helper.   Examples:
   python manage.py add alice mypassword authority      (roles: resident, authority, admin)
   python manage.py password admin NewStrongPassword
   python manage.py demo           (add the demonstration alerts, rainfall and followed places)
   python manage.py demo-clear     (remove everything the demo added)
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backend import store
store.init()
if len(sys.argv) >= 4 and sys.argv[1] == "add":
    role = sys.argv[4] if len(sys.argv) > 4 else "resident"
    assert role in store.ROLES, "role must be resident, authority or admin"
    store.add_user(sys.argv[2], sys.argv[3], role); print("added", sys.argv[2], role)
elif len(sys.argv) == 4 and sys.argv[1] == "password":
    import secrets
    c = store.db(); salt = secrets.token_hex(16)
    c.execute("update users set salt=?, pw=? where username=?", (salt, store._hash(sys.argv[3], salt), sys.argv[2])); c.execute("delete from sessions where username=?", (sys.argv[2],)); c.commit(); c.close()
    print("password changed for", sys.argv[2])
elif len(sys.argv) == 2 and sys.argv[1] == "demo":
    from backend import demo
    from backend.rain import Rain
    print("demonstration data added" if demo.seed(Rain(), force=False) else "demonstration data was already there (use demo-clear first to start again)")
elif len(sys.argv) == 2 and sys.argv[1] == "demo-clear":
    from backend import demo
    print("removed demonstration data,", demo.clear(), "demo alerts deleted")
else:
    print(__doc__)
