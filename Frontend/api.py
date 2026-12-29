"""Local service for the outputs of notebooks 05–08. Load trusted bundles only."""
from pathlib import Path
from datetime import date, timedelta
from statistics import NormalDist
from functools import lru_cache
import hashlib, json
import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import eye, hstack, diags, csr_matrix
from sklearn.metrics import average_precision_score, roc_auc_score, brier_score_loss, precision_score, recall_score
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT/'data/processed'
INV = DATA/'inventory'
MODELS = ROOT/'models'
app = FastAPI(title="Supply Chain Intelligence", version="1.0")
limits = threadpool_limits(limits=2)

class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)

class Order(Input):
    purchase_date: date
    purchase_hour: int = Field(ge=0,le=23)
    promised_date: date
    price: float = Field(ge=0,le=1e9)
    freight: float = Field(ge=0,le=1e9)
    n_items: int = Field(ge=1,le=100000)
    n_sellers: int = Field(ge=1)
    interstate_items: int = Field(ge=0)
    weight_g: float = Field(ge=0,le=1e10)
    volume_cm3: float = Field(ge=0,le=1e12)
    missing_size_items: int = Field(default=0,ge=0)

    @model_validator(mode='after')
    def valid(self):
        if self.promised_date < self.purchase_date:
            raise ValueError('The promise precedes the purchase.')
        if max(self.n_sellers,self.interstate_items,self.missing_size_items)>self.n_items:
            raise ValueError('Item counts and seller count cannot exceed total items.')
        return self

class Pair(Input):
    store_id: str
    item_id: str

class Plan(Input):
    lead: int = Field(default=7,ge=1,le=7)
    service: float = Field(default=.95,ge=.5,le=.999)
    budget: float = Field(default=10000,ge=0,le=1e9)
    opening_days: int = Field(default=10,ge=0,le=365)
    unit_cost: float = Field(default=10,ge=.01,le=1e6)
    fee: float = Field(default=8,ge=0,le=1e6)

def require(ok, message):
    if not ok:
        raise ValueError(message)

def records(df):
    return json.loads(df.to_json(orient='records',date_format='iso'))

def rebuild(bundle):
    # Match Notebook 06 at its saved origin. No demand after the cutoff enters these features.
    h = np.asarray(bundle['history'])
    series = bundle['series'].reset_index(drop=True)
    n = len(series)
    require(h.shape==(n,56),'Expected 56 days of history for each series.')
    dates = pd.date_range(pd.Timestamp(bundle['cutoff'])+pd.Timedelta(days=1),periods=28)
    f = series.loc[series.index.repeat(28)].reset_index(drop=True)
    f['date'] = np.tile(dates,n)
    f['horizon'] = np.tile(np.arange(1,29),n)
    f['weekday'],f['month'] = f.date.dt.weekday,f.date.dt.month
    cal = pd.read_csv(ROOT/'data/raw/walmart/calendar.csv',usecols=['date','event_name_1'],parse_dates=['date']).set_index('date')
    f['event'] = np.tile(cal.loc[dates,'event_name_1'].notna().astype(int),n)
    for w in (7,28,56):
        f[f'mean{w}'] = h[:,-w:].mean(axis=1).repeat(28)
    f['sd28'] = h[:,-28:].std(axis=1).repeat(28)
    f['zero_share'] = (h[:,-28:]==0).mean(axis=1).repeat(28)
    f['weekly'] = np.tile(h[:,-7:],(1,4)).ravel()
    f['lag28'] = h[:,-28:].ravel()
    f['weekday_avg'] = np.tile(h[:,-28:].reshape(n,4,7).mean(axis=1),(1,4)).ravel()
    for s in bundle['stores']:
        f['store_'+s] = (f.store_id==s).astype(int)
    method = bundle['method']
    raw = bundle['estimator'].predict(f[bundle['features']]) if method=='boosted' else f[method].to_numpy()
    f['predicted_sales'] = np.maximum(0,raw)
    radius = f.horizon.map(bundle['calibration'])*(1+f.sd28)
    f['lower_bound'] = (f.predicted_sales-radius).clip(lower=0)
    f['upper_bound'] = f.predicted_sales+radius
    return f

@lru_cache(maxsize=1)
def load():
    delivery = joblib.load(MODELS/'delivery_bundle.joblib')
    demand = joblib.load(MODELS/'demand_bundle.joblib')
    scenarios = pd.read_csv(INV/'Scenario.csv').iloc[0]
    policies = pd.read_csv(INV/'PolicyComparison.csv')
    audit = pd.read_csv(DATA/'delivery_predictions.csv')
    keys = ['store_id','item_id']
    series = demand['series'][keys].astype(str).reset_index(drop=True)
    require(not series.duplicated().any(),'Duplicate series')
    # Keep memory bounded for large historical files.
    frames = []
    for chunk in pd.read_csv(DATA/'Forecast.csv',chunksize=100000,dtype={k:str for k in keys},parse_dates=['date']):
        frames.append(chunk.loc[chunk.data_type.isin(['Test','Future'])].copy())
    panel = pd.concat(frames,ignore_index=True)
    pred = rebuild(demand)
    pred[keys] = pred[keys].astype(str)
    fields = ['predicted_sales','lower_bound','upper_bound']
    def align(kind,offset):
        idx = pred[keys+['date']].copy()
        idx['date'] -= pd.Timedelta(days=offset)
        sub = panel[panel.data_type==kind]
        require(len(sub)==len(idx),'Forecast.csv row count mismatch')
        return idx.merge(sub,how='left',validate='1:1',on=keys+['date'])
    future = align('Future',0)
    test = align('Test',28)
    require(np.allclose(pred[fields],future[fields],atol=1e-6),'Future values differ from the saved model. Rerun 06 and 07.')
    require(np.allclose(test.actual_sales,np.asarray(demand['history'])[:,-28:].ravel()),'Test dates or sales mismatch')
    require(np.isfinite(test[fields]).all().all(),'Invalid test data')
    require(pd.Timestamp(scenarios.plan_date)==future.date.min() and np.allclose(policies.demand,test.actual_sales.sum()),'Inventory inputs differ. Rerun 07.')
    require(((audit.review_flag==(audit.risk>=delivery['threshold'])) | np.isclose(audit.risk,delivery['threshold'],rtol=0,atol=1e-12)).all(),'Delivery threshold mismatch')
    err = test.actual_sales-test.predicted_sales
    total = test.actual_sales.sum()
    evaluation = dict(delivery=dict(AP=average_precision_score(audit.late,audit.risk),
        AUC=roc_auc_score(audit.late,audit.risk),Brier=brier_score_loss(audit.late,audit.risk),
        precision=precision_score(audit.late,audit.review_flag,zero_division=0),
        recall=recall_score(audit.late,audit.review_flag,zero_division=0)),
        forecasting=dict(MAE=err.abs().mean(),RMSE=np.sqrt((err**2).mean()),WAPE=err.abs().sum()/total if total else None,
        coverage=test.actual_sales.between(test.lower_bound,test.upper_bound).mean()),policies=records(policies))
    # Optional provenance: only associate a Phase 10 snapshot if the model hashes match.
    snapshot = None
    for manifest in sorted((ROOT/'reports/phase10').glob('*/inputs.json'),reverse=True):
        if not (manifest.parent/'scores.csv').exists():
            continue
        hashes = json.loads(manifest.read_text(encoding='utf8'))
        if all(hashes.get(k,{}).get('sha256')==hashlib.sha256((MODELS/f'{k}_bundle.joblib').read_bytes()).hexdigest() for k in ['delivery','demand']):
            snapshot = manifest.parent.name
            break
    config = dict(lead=int(scenarios.lead_days),service=float(scenarios.service_target),budget=float(scenarios.budget),
                  opening_days=int(scenarios.opening_days),unit_cost=float(scenarios.unit_cost),fee=float(scenarios.ordering))
    meta = dict(cutoff=str(pd.Timestamp(demand['cutoff']).date()),method=demand['method'],snapshot=snapshot,
        series=records(series),defaults=config,threshold=float(delivery['threshold']),
        total_units=float(future.predicted_sales.sum()),start=str(future.date.min().date()),end=str(future.date.max().date()))
    return delivery,series,test,future,meta,evaluation

@app.get('/health')
def health():
    try:
        *_,meta,_ = load()
        return {'status':'ready',**meta}
    except (ValueError,KeyError,FileNotFoundError,ImportError) as e:
        raise HTTPException(503,str(e)) from e

@app.post('/predict-delivery')
def predict_delivery(o:Order):
    bundle = load()[0]
    x = dict(promise_days=(o.promised_date-o.purchase_date).days,weekday=o.purchase_date.weekday(),
        month=o.purchase_date.month,hour=o.purchase_hour,price=o.price,freight=o.freight,n_items=o.n_items,
        n_sellers=o.n_sellers,interstate=o.interstate_items/o.n_items,missing_share=o.missing_size_items/o.n_items,
        weight=o.weight_g,volume=o.volume_cm3)
    frame = pd.DataFrame([x])[bundle['features']]
    risk = float(bundle['model'].predict_proba(frame)[0,1])
    threshold = float(bundle['threshold'])
    return dict(risk=risk,threshold=threshold,review=risk>=threshold,features=x)

@app.post('/forecast-demand')
def forecast_demand(pair:Pair):
    _,series,test,future,*_ = load()
    matches = series.index[(series.store_id==pair.store_id)&(series.item_id==pair.item_id)]
    if not len(matches):
        raise HTTPException(404,'Unknown product and store combination')
    i = matches[0]*28
    cols = ['date','actual_sales','predicted_sales','lower_bound','upper_bound']
    return dict(test=records(test.iloc[i:i+28][cols]),future=records(future.iloc[i:i+28][cols]))

def allocate(requested,core,p):
    n = len(requested)
    if p.budget >= requested.sum()*p.unit_cost+np.count_nonzero(requested)*p.fee:
        return requested.copy()
    if p.budget < p.unit_cost+p.fee:
        return np.zeros(n,dtype=int)
    upper = np.r_[core,requested-core,(requested>0).astype(int)]
    spend = np.r_[np.full(2*n,p.unit_cost),np.full(n,p.fee)]
    cap = hstack([eye(n),eye(n),-diags(requested.astype(float))])
    active = hstack([-eye(n),-eye(n),eye(n)])
    sol = milp(c=-np.r_[np.ones(n),np.full(n,.25),np.zeros(n)],integrality=np.ones(3*n),
        bounds=Bounds(np.zeros(3*n),upper),options={'time_limit':20.0},
        constraints=[LinearConstraint(cap,-np.inf,0), LinearConstraint(active,-np.inf,0),
                     LinearConstraint(csr_matrix(spend[None,:]),-np.inf,p.budget)])
    if not sol.success:
        raise HTTPException(503,'Solver did not finish. Use a smaller product sample or another budget.')
    return np.rint(sol.x[:n]+sol.x[n:2*n]).astype(int)

@app.post('/optimize-inventory')
def optimize_inventory(p:Plan):
    _,series,test,future,meta,_ = load()
    history = test.actual_sales.to_numpy().reshape(-1,28)
    forecasts = future.predicted_sales.to_numpy().reshape(-1,28)
    stock = np.ceil(history.mean(axis=1)*p.opening_days).astype(int)
    sd = history.std(axis=1,ddof=1)
    z = NormalDist().inv_cdf(p.service)
    before = forecasts[:,:p.lead].sum(axis=1)
    after = forecasts[:,p.lead:p.lead+7].sum(axis=1)
    buffer = np.ceil(z*sd*np.sqrt(p.lead+7)).astype(int)
    net = after-np.maximum(0,stock-before)
    requested = np.maximum(0,np.ceil(net+buffer)).astype(int)
    core = np.maximum(0,np.ceil(net)).astype(int)
    qty = allocate(requested,core,p)
    costs = qty*p.unit_cost+(qty>0)*p.fee
    require(costs.sum()<=p.budget+1e-6 and (qty>=0).all() and (qty<=requested).all(),'Infeasible plan')
    plan = series.assign(stock=stock,forecast_28d=forecasts.sum(axis=1),early_shortage=np.maximum(0,before-stock),
        reorder_point=np.ceil(before+np.ceil(z*sd*np.sqrt(p.lead))).astype(int),cycle_buffer=buffer,
        requested=requested,recommended=qty,deferred=requested-qty,spend=costs)
    return dict(spend=float(costs.sum()),arrival=str(date.fromisoformat(meta['start'])+timedelta(days=p.lead)),
        requested=int(requested.sum()),recommended=int(qty.sum()),plan=records(plan))

@app.get('/model-performance')
def performance():
    return load()[-1]
