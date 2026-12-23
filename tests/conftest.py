# до импорта приложения задаём базу в памяти по умолчанию, в тестах API подключение подменяется
import os
os.environ.setdefault('DATABASE_URL', 'sqlite:///:memory:')
