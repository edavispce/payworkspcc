import base64
import json
import os
import re
import pandas as pd
from datetime import datetime, timedelta

import mysql.connector
import requests
from dotenv import load_dotenv

load_dotenv()
CUSTOMER_NUMBER = 'B03197'
RDS_USER = os.getenv('USER_RDS').strip()
RDS_PASSWORD = os.getenv('PASSWORD_RDS').strip()
RDS_TABLE = 'pcc_payworks'

db_config = {
    "host": "mariadb-1.cdikwocuuya2.us-west-2.rds.amazonaws.com",
    "user": RDS_USER,
    "password": RDS_PASSWORD,
    "database": "ai_call_analysis",
}

TIMESHEET_COLUMNS = [
    "startDate",
    "hours",
    "firstName",
    "lastName",
    "employeeId",
]

TIMESHEET_COLUMN_TYPES = {
    "startDate": "DATETIME",
    "hours": "DECIMAL(10, 2)",
    "firstName": "VARCHAR(255)",
    "lastName": "VARCHAR(255)",
    "employeeId": "INT",
}

def authenticate():
    client_id = os.getenv('PAYWORKS_CLIENT_ID').strip()
    client_secret = os.getenv('PAYWORKS_CLIENT_SECRET2').strip()
    base_url = os.getenv('PAYWORKS_BASE_URL').strip()
    ## base64 encode the client_id and client_secret
    ## authenticate/api/v1/auth
    credentials = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    headers={
            "Content-Type": "application/json",
            "Authorization": f"Basic {credentials}",
    }
    response = requests.post(f"{base_url}/authenticate/api/v1/auth", headers=headers, data=json.dumps({'customerNumber': CUSTOMER_NUMBER}))
    return response.json().get('payworksApiSession')

def get_timehseets(session, start_date, end_date):
    base_url = os.getenv('PAYWORKS_BASE_URL').strip()
    client_id = os.getenv('PAYWORKS_CLIENT_ID').strip()
    client_secret = os.getenv('PAYWORKS_CLIENT_SECRET2').strip()
    credentials = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Basic {credentials}',
        'payworksApiSession': session

    }
    response = requests.get(f"{base_url}/timemanagement/api/v1/timesheets", headers=headers, params={'startDate': start_date, 'endDate': end_date})
    return response.json()

def get_employees(session):
    base_url = os.getenv('PAYWORKS_BASE_URL').strip()
    client_id = os.getenv('PAYWORKS_CLIENT_ID').strip()
    client_secret = os.getenv('PAYWORKS_CLIENT_SECRET2').strip()
    credentials = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Basic {credentials}',
        'payworksApiSession': session
    }
    response = requests.get(f"{base_url}/employee/api/v1/employees", headers=headers)
    return response.json()

def save_to_database(merged_df):
    if merged_df.empty:
        return

    df = merged_df[TIMESHEET_COLUMNS].copy()

    saved_dates = pd.to_datetime(df["startDate"], errors="coerce")
    df["startDate"] = saved_dates.dt.strftime("%Y-%m-%d %H:%M:%S")
    df.loc[saved_dates.isna(), "startDate"] = None

    df["hours"] = pd.to_numeric(df["hours"], errors="coerce")
    df["employeeId"] = pd.to_numeric(df["employeeId"], errors="coerce")
    for col in TIMESHEET_COLUMNS:
        df[col] = df[col].where(pd.notnull(df[col]), None)

    column_defs = ", ".join(
        f"{col} {TIMESHEET_COLUMN_TYPES[col]}" for col in TIMESHEET_COLUMNS
    )
    columns = ", ".join(TIMESHEET_COLUMNS)
    placeholders = ", ".join(["%s"] * len(TIMESHEET_COLUMNS))
    rows = [tuple(row) for row in df.itertuples(index=False, name=None)]

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()
    try:
        ## drop table if exists
        cursor.execute(f"DROP TABLE IF EXISTS {RDS_TABLE}")
        cursor.execute(
            f"CREATE TABLE IF NOT EXISTS {RDS_TABLE} "
            f"(id INT AUTO_INCREMENT PRIMARY KEY, {column_defs})"
        )
        cursor.executemany(
            f"INSERT INTO {RDS_TABLE} ({columns}) VALUES ({placeholders})",
            rows,
        )
        conn.commit()
        print(f"Saved {len(rows)} rows to {RDS_TABLE}")
    finally:
        cursor.close()
        conn.close()

def slice_timehseets(timehseets, employees):
   ## make pandas dataframe from timehseets
   timehseets_df = pd.DataFrame(timehseets)
   print(timehseets_df.head())
   ## make pandas dataframe from employees
   ## remove the employee key from employees
   employees_list = []
   for employee in employees:
    employee = employee['employee']
    employees_list.append(employee)
   employees_df = pd.DataFrame(employees_list)
   print(employees_df.head())
   ## merge timehseets and employees on employeeId
   merged_df = pd.merge(timehseets_df, employees_df, on='employeeId', how='left')
   merged_df = merged_df[merged_df['exceptionDepartment'] == 'PCC']
   ## print merged dataframe
   save_to_database(merged_df)



def daily_update():
    session = authenticate()
    start_date = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
    end_date = datetime.now().strftime('%Y-%m-%d')
    timehseets = get_timehseets(session, start_date, end_date)
    employees = get_employees(session)
    slice_timehseets(timehseets, employees)



def initial_update():
    session = authenticate()
    start_date = '2026-01-01'
    end_date = datetime.now().strftime('%Y-%m-%d')
    timehseets = get_timehseets(session, start_date, end_date)
    employees = get_employees(session)
    slice_timehseets(timehseets, employees)

if __name__ == '__main__':
    #initial_update()
    daily_update()