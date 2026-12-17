"""Initialize PyMySQL as MySQLdb driver for shared hosting compatibility."""
import pymysql

# Django 5.x expects mysqlclient >= 2.2.1; PyMySQL is wire-compatible for ORM operations.
pymysql.version_info = (2, 2, 1, "final", 0)
pymysql.install_as_MySQLdb()
