"""Access to the local MySQL database and to the remote alarm database.

All passwords are environment variables. See .env.example.
"""

import os.path
from sshtunnel import SSHTunnelForwarder
import mysql.connector
import datetime
import time as tm
import paramiko, pymysql
import pandas as pd


def datetime_in_s():
    d = datetime.datetime.now()
    timeR = int(d.microsecond % 1e6)
    delta = datetime.timedelta(microseconds=timeR)
    x = d - delta
    return x


def datetime_in_1e5micro():
    d = datetime.datetime.now()
    timeR = int(d.microsecond % 1e5)
    delta = datetime.timedelta(microseconds=timeR)
    x = d - delta
    return x


def early_datetime():
    d = datetime.datetime.now()
    timeR = int(d.microsecond % 1e5)
    delta = datetime.timedelta(microseconds=timeR)
    x = d - delta - datetime.timedelta(microseconds=1e5)
    return x


def later_datetime():
    d = datetime.datetime.now()
    timeR = int(d.microsecond % 1e5)
    delta = datetime.timedelta(microseconds=timeR)
    x = d - delta + datetime.timedelta(microseconds=1e5)
    return x


def UNIX_time(self):
    return int(tm.time())


class mydatabase:
    def __init__(self):
        self.db = mysql.connector.connect(
            host=os.environ.get("SBC_DB_HOST", "localhost"),
            user="slowcontrol",
            passwd=os.environ.get("SLOWCONTROL_LOCAL_TOKEN"),
            database="SBCslowcontrol",
        )

        self.mycursor = self.db.cursor()
        self.stack = pd.DataFrame(columns=["Instrument", "Time", "Value"])

    def query(self, statement):
        try:
            self.mycursor.execute(statement)
        except:
            print("Statement formal is wrong, please check it")

    # user slowcontrol doesn't have permission to create tables. Besides, table columVn name should be different

    def show_tables(self, key=None):
        if key is None:
            self.mycursor.execute(
                "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = 'SBCslowcontrol'"
            )
        else:
            self.mycursor.execute(
                "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = 'sbc' AND TABLE_NAME LIKE '%{}%'".format(
                    key
                )
            )
        result = self.mycursor.fetchall()
        print(result)

    def insert_data_into_datastorage(self, instrument, time, value):
        # time must be like '2021-02-17 20:36:26' or datetime.datetime(yy,mm,dd,hh,mm,ss)
        # value is a decimal from -9999.999 to 9999.999
        # name must be consistent with P&ID
        data = (instrument, time, value)
        self.mycursor.execute(
            "INSERT INTO DataStorage (Instrument, Time, Value) VALUES(%s, %s, %s);", data
        )
        self.db.commit()

    def insert_data_into_datastorage_wocommit(self, instrument, time, value):
        # time must be like '2021-02-17 20:36:26' or datetime.datetime(yy,mm,dd,hh,mm,ss)
        # value is a decimal from -9999.999 to 9999.999
        # name must be consistent with P&ID
        data = (instrument, time, value)
        self.mycursor.execute(
            "INSERT INTO DataStorage (Instrument, Time, Value) VALUES(%s, %s, %s);", data
        )

    def insert_data_into_stack(self, instrument, time, value):
        # time must be like '2021-02-17 20:36:26' or datetime.datetime(yy,mm,dd,hh,mm,ss)
        # value is a decimal from -9999.999 to 9999.999
        # name must be consistent with P&ID
        data = (instrument, time, value)
        new_df = pd.DataFrame(
            {"Instrument": instrument, "Time": time, "Value": value}, index=[len(self.stack)]
        )
        self.stack = pd.concat((self.stack, new_df), axis=0, ignore_index=True)

    def sort_stack(self):
        self.stack = self.stack.sort_values(by=["Time"])
        self.stack = self.stack.reset_index(drop=True)

    def convert_stack_into_queries(self):
        for idx in self.stack.index:
            newdata = (
                self.stack["Instrument"][idx],
                self.stack["Time"][idx],
                self.stack["Value"][idx],
            )

            self.mycursor.execute(
                "INSERT INTO DataStorage (Instrument, Time, Value) VALUES(%s, %s, %s);", newdata
            )

    def drop_stack(self):
        self.stack = self.stack.iloc[0:0]

    def insert_data_into_metadata(self, instrument, Description, Unit):
        # time must be like '2021-02-17 20:36:26' or datetime.datetime(yy,mm,dd,hh,mm,ss)
        # value is a decimal from -9999.999 to 9999.999
        # name must be consistent with P&ID
        data = (instrument, Description, Unit)
        self.mycursor.execute("INSERT INTO MetaDataStorage VALUES(%s, %s, %s);", data)
        self.db.commit()

    def show_data_datastorage(self, start_time=None, end_time=None):
        print(start_time, end_time)
        query = "SELECT * FROM DataStorage"
        self.mycursor.execute(query)
        for ID, Instrument, Time, Value in self.mycursor:
            print(str("DataStorage" + "| {} | {} | {}".format(Instrument, Time, Value)))

    def show_data_metadatastorage(self):
        query = "SELECT * FROM MetaDataStorage"
        self.mycursor.execute(query)
        for Instrument, Description, unit in self.mycursor:
            print(str("MetaDataStorage" + "| {} | {} | {}".format(Instrument, Description, unit)))

    # No permission on user sbcslowcontrol

    def close_database(self):
        self.mycursor.close()
        self.db.close()


class COUPP_database:
    def __init__(self):
        # save the password in ENV at sbcslowcontrol machine
        self.home = os.path.expanduser("~")
        self.sql_hostname = "localhost"
        self.sql_username = os.environ.get("SBC_WATCHDOG_DB_USER")
        self.sql_password = os.environ.get("COUPP_SQL_TOKEN")
        self.sql_main_database = os.environ.get("SBC_WATCHDOG_DB_NAME")
        self.sql_port = 3306
        self.ssh_host = os.environ.get("SBC_WATCHDOG_SSH_HOST")
        self.ssh_password = os.environ.get("PEGASUS_SSH_TOKEN")
        self.ssh_user = os.environ.get("SBC_WATCHDOG_SSH_USER")
        self.ssh_port = 22

    def ssh_write(self):
        with SSHTunnelForwarder(
            (self.ssh_host, self.ssh_port),
            ssh_username=self.ssh_user,
            ssh_password=self.ssh_password,
            remote_bind_address=(self.sql_hostname, self.sql_port),
        ) as tunnel:

            self.db = pymysql.connect(
                host="localhost",
                user=self.sql_username,
                passwd=self.sql_password,
                database=self.sql_main_database,
                port=tunnel.local_bind_port,
            )
            self.mycursor = self.db.cursor()
            self.update_alarm()
            self.close_database()

    def ssh_select(self):
        with SSHTunnelForwarder(
            (self.ssh_host, self.ssh_port),
            ssh_username=self.ssh_user,
            ssh_password=self.ssh_password,
            remote_bind_address=(self.sql_hostname, self.sql_port),
        ) as tunnel:
            print("pointer 0")
            print(tunnel.local_bind_port)
            self.db = pymysql.connect(
                host="127.0.0.1",
                user=self.sql_username,
                passwd=self.sql_password,
                database=self.sql_main_database,
                port=tunnel.local_bind_port,
            )
            self.mycursor = self.db.cursor()
            self.show_data()
            self.close_database()

    def ssh_state_only(self):
        with SSHTunnelForwarder(
            (self.ssh_host, self.ssh_port),
            ssh_username=self.ssh_user,
            ssh_password=self.ssh_password,
            remote_bind_address=(self.sql_hostname, self.sql_port),
        ) as tunnel:
            print("pointer 0")
            print(tunnel.local_bind_port)
            self.db = pymysql.connect(
                host="127.0.0.1",
                user=self.sql_username,
                passwd=self.sql_password,
                database=self.sql_main_database,
                port=tunnel.local_bind_port,
            )
            self.mycursor = self.db.cursor()
            state = self.show_status()
            self.close_database()
        return state

    def show_data(self, start_time=None, end_time=None):
        print(start_time, end_time)
        query = "SELECT * FROM sbc_FNAL_alarms"
        self.mycursor.execute(query)
        for id, datime, alarm_state, alarm_message in self.mycursor:
            print(str("Alarm_info" + "| {} | {} | {}".format(datime, alarm_state, alarm_message)))

    def show_status(self, start_time=None, end_time=None):
        print(start_time, end_time)
        query = "SELECT * FROM sbc_FNAL_alarms"
        self.mycursor.execute(query)
        for id, datime, alarm_state, alarm_message in self.mycursor:
            print(str("Alarm_info" + "| {} | {} | {}".format(datime, alarm_state, alarm_message)))
        return alarm_state

    def update_alarm(self):
        Unixtime = int(tm.time())
        state = "OK"
        message = "AOK"
        data = (Unixtime, state, message)
        self.mycursor.execute(
            "UPDATE sbc_FNAL_alarms SET datime=%s, alarm_state=%s, alarm_message=%s WHERE id=1;",
            data,
        )
        self.db.commit()

    def ssh_alarm(self, message="AOK"):
        with SSHTunnelForwarder(
            (self.ssh_host, self.ssh_port),
            ssh_username=self.ssh_user,
            ssh_password=self.ssh_password,
            remote_bind_address=(self.sql_hostname, self.sql_port),
        ) as tunnel:

            self.db = pymysql.connect(
                host="localhost",
                user=self.sql_username,
                passwd=self.sql_password,
                database=self.sql_main_database,
                port=tunnel.local_bind_port,
            )
            self.mycursor = self.db.cursor()

            self.update_status(message)
            # limit the max lengh of the string
            self.close_database()

    def update_status(self, message="AOK"):
        Unixtime = int(tm.time())
        state = "ALARM"

        data = (Unixtime, state, message)
        self.mycursor.execute(
            "UPDATE sbc_FNAL_alarms SET datime=%s, alarm_state=%s, alarm_message=%s WHERE id=1;",
            data,
        )
        self.db.commit()

    def close_database(self):
        self.mycursor.close()
        self.db.close()

    def test_gateway(self):
        ssh_config = {
            "hostname": self.ssh_host,
            "port": 22,
            "username": self.ssh_user,
            "password": self.ssh_password,
        }

        # MySQL connection details
        db_config = {
            "host": self.sql_hostname,
            "user": self.sql_username,
            "password": self.sql_password,
            "database": self.sql_main_database,
        }

        # Establish an SSH connection
        ssh_client = paramiko.SSHClient()
        ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        try:
            ssh_client.connect(**ssh_config)

            # MySQL connection through SSH tunnel
            with ssh_client.get_transport().open_channel(
                "direct-tcpip", (db_config["host"], 3306), ("localhost", 0)
            ) as tunnel:
                db_config["host"] = "127.0.0.1"
                db_config["port"] = tunnel.local_address[1]

                # Establish a connection to the MySQL database
                connection = mysql.connector.connect(**db_config)
                # # Example: Insert data into a table
                # # Commit changes and close connection
                connection.close()

        finally:
            ssh_client.close()


# test sbcslowcontrol database
if __name__ == "__main__":

    db = mydatabase()
    # # unix_timestamp = int(dt.replace(tzinfo=datetime.timezone.utc).timestamp())
    # # print(unix_timestamp)
    # # db.insert_data_into_datastorage("test",dt,500.55)

    # test datetime function

# test NW sbc alarm database


# test datetime function
