import argparse
from getpass import getpass
from sqlalchemy import select
from app.db.database import SessionLocal
from app.models.user import User
from app.core.security import hasher

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Create a local SCAI user')
    parser.add_argument('username')
    parser.add_argument('role', choices=['admin', 'operator', 'viewer', 'driver', 'distributor', 'customer'])
    parser.add_argument('--warehouse-id', type=int, default=None)
    args = parser.parse_args()
    username = args.username.strip().lower()
    if not 1 <= len(username) <= 100:
        parser.error('Invalid username')
    password = getpass('Password (12+ characters): ')
    if not 12 <= len(password) <= 1024 or password != getpass('Confirm password: '):
        parser.error('Invalid password or passwords do not match')
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.username == username)):
            parser.error('User already exists')
        db.add(
            User(
                username=username,
                password_hash=hasher.hash(password),
                role=args.role,
                assigned_warehouse_id=args.warehouse_id,
            )
        )
        db.commit()
    print('User created')
