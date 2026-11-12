"""Explicit local PostgreSQL profile; does not change the existing database."""
import os
os.environ['DB_ENGINE'] = 'postgresql'
os.environ['DB_NAME'] = 'recommendation_local'
os.environ['DB_USER'] = 'recommendation_local'
os.environ['DB_PASSWORD'] = 'local-development-only'
os.environ['DB_HOST'] = '127.0.0.1'
os.environ['DB_PORT'] = '55432'
from .settings import *  # noqa
