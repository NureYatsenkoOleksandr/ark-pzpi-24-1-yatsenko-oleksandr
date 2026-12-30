"""Порівняння відповідей API до і після рефакторингу на імітації бази даних.

Запуск: python compare_versions.py <тека, у якій лежить пакет app> > result.json
Виконати для старої та нової версії main.py і порівняти два файли result.json.
"""
import sys,json,types,itertools
sys.path.insert(0,sys.argv[1])
try: import pyodbc
except Exception:
    pyodbc=types.ModuleType('pyodbc'); pyodbc.Error=type('Error',(Exception,),{}); sys.modules['pyodbc']=pyodbc
from decimal import Decimal
from contextlib import contextmanager
import app.main as m
from fastapi.testclient import TestClient
c=TestClient(m.app,raise_server_exceptions=False); out=[]
S={}
class Cur:
    description=None; rowcount=0
    def execute(s,sql,*a):
        S.setdefault('log',[]).append([' '.join(sql.split()),[str(x) for x in a]]); s.rowcount=S.get('rc',0)
        if S.get('exc'): raise S['exc']
        if 'FROM Trip t' in sql:
            cols="trip_id departure_time arrival_time route_id origin destination distance_km information bus_id registration_number model capacity driver_id name surname phone_number".split()
            s.r=[S['head']] if S.get('head') else []
        elif 'FROM Ticket' in sql: cols="ticket_id passenger_name seat_number price description".split(); s.r=S.get('t',[])
        else: cols=[]; s.r=[]
        s.description=[(x,) for x in cols]
    def fetchone(s): return s.r[0] if s.r else None
    def fetchall(s): return s.r
@contextmanager
def gc(commit=False,autocommit=False): S.setdefault('log',[]).append([commit,autocommit]); yield Cur()
m.get_cursor=gc
def go(meth,url,**k):
    r=c.request(meth,url,**k); out.append([meth,url,r.status_code,r.text,S.pop('log',[])])
def head(cap,drv): return (1,'06:00','09:00',2,'Kyiv','Odesa',475,None,3,'AA1','Neoplan',cap,drv,'A','B','1')
T=[(1,'x',1,Decimal('300.50'),None),(2,'y',None,None,'d'),(3,'z',3,Decimal('10'),None)]
for cap,drv,t in itertools.product((None,2,50),(None,7),([],T)):
    S.update(head=head(cap,drv),t=t); go('GET','/api/trips/1')
S['head']=None; go('GET','/api/trips/1')
for rc in (0,1):
    S['rc']=rc; go('DELETE','/api/tickets/5'); go('DELETE','/api/routes/5')
codes=[None,0,547,2601,2627,1205,49999,50000,50001,50002,50003,50010,50011,50012,50013,50014,50999]
for n in codes:
    for st in ('42000','08001','HYT00','IM002'):
        S['exc']=pyodbc.Error(st,f'[{st}] [Microsoft][ODBC][SQL Server]Msg ({n}) (X)' if n is not None else 'no conn')
        go('GET','/api/trips/1'); go('DELETE','/api/tickets/5'); go('POST','/api/admin/cashback',json=dict(percent=1,min_sum=1))
print(json.dumps(out))
