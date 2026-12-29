"""Integration checks against local project files. No running server needed."""
from fastapi.testclient import TestClient
from api import app,load,rebuild,MODELS,allocate,Plan
import numpy as np
import joblib
import pandas as pd

def check():
    client=TestClient(app)
    status=client.get('/health')
    assert status.status_code==200,status.text
    meta=status.json()
    pair=meta['series'][0]
    response=client.post('/forecast-demand',json=pair).json()
    assert len(response['test'])==len(response['future'])==28
    assert all(x['actual_sales'] is None for x in response['future'])
    assert client.post('/forecast-demand',json=dict(pair,item_id='unknown-product')).status_code==404
    order=dict(purchase_date='2018-04-03',purchase_hour=14,promised_date='2018-04-15',
        price=150,freight=25,n_items=2,n_sellers=1,interstate_items=1,weight_g=1500,volume_cm3=6200)
    result=client.post('/predict-delivery',json=order).json()
    assert result['features']['promise_days']==12 and result['features']['interstate']==.5
    assert 0<=result['risk']<=1 and result['review']==(result['risk']>=result['threshold'])
    for change in [dict(n_sellers=3),dict(promised_date='2018-04-02'),dict(price=-1)]:
        assert client.post('/predict-delivery',json=dict(order,**change)).status_code==422
    for budget in [0,7,18,10000,100000000]:
        plan=client.post('/optimize-inventory',json={'budget':budget}).json()
        assert plan['spend']<=budget+1e-6 and 0<=plan['recommended']<=plan['requested']
        assert sum(row['recommended'] for row in plan['plan'])==plan['recommended']
    assert client.post('/optimize-inventory',json={'budget':-1}).status_code==422
    assert client.get('/model-performance').json()['forecasting']['MAE']>=0
    bundle=joblib.load(MODELS/'demand_bundle.joblib')
    for method in ['weekly','mean28','weekday_avg']:
        frame=rebuild(dict(bundle,method=method,estimator=None))
        assert np.allclose(frame.predicted_sales,frame[method])
    print('Passed: all routes, input validation, budgets, saved predictions and three baseline rules.')
if __name__=='__main__':
    check()
