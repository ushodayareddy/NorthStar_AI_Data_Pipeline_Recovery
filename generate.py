import pandas as pd,json
from pathlib import Path
d=Path('input')
d.mkdir(exist_ok=True)
def save(name,cols,rows):
    pd.DataFrame(rows,columns=cols.split()).to_csv(d/(name+'.csv'),index=False)
orders=[[i,i,i%10,'2026-12-20' if i<=5 else '2026-12-26',1,100,0,'web'] for i in range(1,501)]
cols='order_id customer_id product_id order_date quantity unit_price discount source_system'
for name,rows in [('orders_batch',orders),('partial',orders[:320]),('retry',orders*2),('drift',orders),('quality',[r[:4]+[-1]+r[5:] if r[0]<=15 else r for r in orders])]:
    save(name,cols.replace('quantity','qty') if name=='drift' else cols,rows)
save('payments_batch','payment_id order_id amount payment_status payment_time',[[i,min(i,490),80 if i==1 else 100,'success','2026-12-26'] for i in range(1,492)])
save('inventory_snapshot','product_id snapshot_date available_quantity warehouse_id',[[i,'2026-12-26',200,1] for i in range(10)])
runs=[]; tasks=[]; logs=[]; dq=[]
for i,(stage,msg,n,status) in enumerate([('load','Load interrupted',320,'FAILED'),('load','Timeout then retry',1000,'WARNING'),('payments','Settlement discrepancy',491,'WARNING'),('ingest','Missing required column',0,'FAILED'),('increment','Older events excluded',495,'WARNING'),('quality','Invalid quantities',500,'SUCCESS')],1):
    a='2026-12-26 08:00'; b='2026-12-26 08:05'
    runs.append([i,'orders',a,b,status,500,500,0,n])
    tasks.append([i,i,stage,status,300,500,n])
    logs.append([b,i,stage,'ERROR' if status=='FAILED' else 'WARN',f'E{i}',msg])
    dq.append([i,'positive_quantity',500,15 if i==6 else 0,'FAIL' if i==6 else 'PASS'])
save('pipeline_runs','run_id pipeline_name start_time end_time status source_count processed_count rejected_count loaded_count',runs)
save('pipeline_tasks','run_id task_id task_name task_status duration_seconds rows_read rows_written',tasks)
save('pipeline_logs','timestamp run_id stage severity error_code message',logs)
save('data_quality_results','run_id rule_name checked_count failed_count status',dq)
json.dump(dict(source_paths=[p.name for p in d.glob('*.csv')],threshold=.02,watermark='2026-12-24',retry_limit=1,allowed=['restart','deduplicate','backfill']),open(d/'pipeline_config.json','w'),indent=2)
json.dump(pd.DataFrame(orders,columns=cols.split()).dtypes.astype(str).to_dict(),open(d/'schema.json','w'),indent=2)
