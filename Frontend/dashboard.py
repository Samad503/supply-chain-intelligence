"""Streamlit front end. All scoring and allocation happen in FastAPI."""
import datetime as dt
import requests
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

BASE = 'http://127.0.0.1:8000'
st.set_page_config(page_title='Supply Chain Intelligence',page_icon='📦',layout='wide')
st.markdown("""<style>
.block-container{max-width:1280px;padding-top:3.7rem}
[data-testid="stMetric"]{border:1px solid #dce5eb;border-radius:13px;padding:14px 18px}
[data-testid="stMetricValue"]{font-size:1.75rem;font-weight:600}
h1,h2,h3{letter-spacing:-.035em}
.eyebrow{color:#078477;font-size:12px;font-weight:700;letter-spacing:.14em;margin-bottom:3px}
</style>""",unsafe_allow_html=True)

def call(route,body=None):
    try:
        res = requests.request('GET' if body is None else 'POST',BASE+route,json=body,timeout=60)
        if not res.ok:
            try:
                err=res.json()['detail']
                if isinstance(err,list):
                    err=' • '.join(e['msg'] for e in err)
            except (ValueError,KeyError):
                err='Check the API terminal for details.'
            st.error(str(err))
            st.stop()
        return res.json()
    except requests.RequestException:
        st.error('Cannot reach the local API. Start phase11/launch.py from your project folder and refresh this page.')
        st.stop()

def cards(*items):
    for col,(name,value) in zip(st.columns(len(items)),items):
        col.metric(name,value)

def download(df,name):
    st.download_button('Download CSV',df.to_csv(index=False).encode(),name,'text/csv')

def heading(tag,title,blurb):
    st.markdown(f'<div class="eyebrow">{tag}</div>',unsafe_allow_html=True)
    st.title(title)
    st.caption(blurb)

def chart(fig,y='Units',height=340):
    fig.update_layout(height=height,margin=dict(l=12,r=15,t=12,b=10),hovermode='x unified',
        legend=dict(orientation='h',y=-.15),yaxis_title=y,plot_bgcolor='rgba(0,0,0,0)')
    fig.update_yaxes(rangemode='tozero',gridcolor='rgba(120,140,150,.16)')
    st.plotly_chart(fig,width='stretch',config={'displayModeBar':False})

def pct(x):
    return 'N/A' if x is None else f'{x:.1%}'

meta = call('/health')
pairs = pd.DataFrame(meta['series'])
with st.sidebar:
    st.header('Supply chain')
    st.caption('LOCAL WORKSPACE  /  PHASE 11')
    page=st.radio('Workspace',['Overview','Delivery risk','Demand forecast','Inventory planner','Performance'],label_visibility='collapsed')
    st.divider()
    st.success('API connected')
    st.link_button('Explore API docs',BASE+'/docs')
    if meta['snapshot']:
        st.caption('Matching MLflow model snapshot')
        st.code(meta['snapshot'])
        st.link_button('MLflow • if running','http://127.0.0.1:5000')
    st.caption('Restart the launcher after regenerating files in notebooks 05–08.')

if page=='Overview':
    heading('01  /  M5 RETAIL','Demand overview',f"Forecast window  •  {meta['start']} to {meta['end']}  •  Selected products only")
    results=call('/model-performance')
    default=call('/optimize-inventory',meta['defaults'])
    plan=pd.DataFrame(default['plan'])
    cards(('Forecast units',f"{meta['total_units']:,.0f}"),('Stores',pairs.store_id.nunique()),
          ('Products',pairs.item_id.nunique()),('Test WAPE',pct(results['forecasting']['WAPE'])))
    left,right=st.columns([3,2])
    with left:
        st.subheader('28-day demand by store')
        stores=plan.groupby('store_id').forecast_28d.sum().sort_values(ascending=False)
        chart(go.Figure(go.Bar(x=stores.index,y=stores.values,marker_color='#087F76',text=stores.round(0),textposition='auto')),height=285)
    with right:
        st.subheader('Products to watch')
        st.caption('Highest projected shortages before replenishment arrives, under default assumptions.')
        risk=plan[plan.early_shortage>0].nlargest(6,'early_shortage')
        if risk.empty:
            st.success('No projected shortages before the first shipment.')
        else:
            st.dataframe(risk[['store_id','item_id','early_shortage']].round(1),hide_index=True)
    st.info('M5 forecasts use the last date in your historical data. Olist delivery risk is a separate analysis. Inventory and costs are simulated.')
elif page=='Delivery risk':
    heading('02  /  OLIST','Delivery risk','Estimate late arrival for an order at checkout. The model was trained on completed Brazilian deliveries.')
    with st.form('order'):
        a,b,c=st.columns(3)
        purchase=a.date_input('Purchase date',dt.date(2018,4,3),min_value=dt.date(2010,1,1),max_value=dt.date(2050,1,1))
        promised=b.date_input('Promised date',dt.date(2018,4,15),min_value=dt.date(2010,1,1),max_value=dt.date(2050,1,1))
        hour=c.number_input('Purchase hour',0,23,14)
        price=a.number_input('Total price (BRL)',0.,value=150.)
        freight=b.number_input('Total freight (BRL)',0.,value=25.)
        items=c.number_input('Items',1,value=2)
        sellers=a.number_input('Sellers',1,value=1)
        interstate=b.number_input('Items crossing state lines',0,value=1)
        missing=c.number_input('Items missing size or weight',0,value=0)
        weight=a.number_input('Combined weight (g)',0.,value=1500.)
        volume=b.number_input('Combined volume (cm³)',0.,value=6200.)
        submit=st.form_submit_button('Estimate risk',type='primary')
    if submit:
        result=call('/predict-delivery',dict(purchase_date=str(purchase),purchase_hour=hour,promised_date=str(promised),
             price=price,freight=freight,n_items=items,n_sellers=sellers,interstate_items=interstate,
             weight_g=weight,volume_cm3=volume,missing_size_items=missing))
        cut=result['threshold']
        cards(('Estimated delay risk',pct(result['risk'])),('Review threshold',pct(cut) if cut<=1 else 'Review none'),
              ('Action','Review order' if result['review'] else 'Standard processing'))
        st.caption('The threshold comes from the cost assumptions in notebook 05. This score does not predict cancellations.')
        with st.expander('Model inputs'):
            st.json(result['features'])
elif page=='Demand forecast':
    heading('03  /  M5 RETAIL','Daily demand',f"Forecast through {meta['end']}  •  Selected method: {meta['method']}")
    a,b=st.columns(2)
    store=a.selectbox('Store',sorted(pairs.store_id.unique()))
    item=b.selectbox('Product',sorted(pairs.loc[pairs.store_id==store,'item_id']))
    data=call('/forecast-demand',dict(store_id=store,item_id=item))
    test,future=[pd.DataFrame(data[k]) for k in ['test','future']]
    for d in (test,future):
        d['date']=pd.to_datetime(d.date).dt.date
    cards(('Last 28 days sold',f'{test.actual_sales.sum():,.0f}'),('Next 28 days',f'{future.predicted_sales.sum():,.1f}'),
          ('Peak forecast day',str(future.loc[future.predicted_sales.idxmax(),'date'])))
    fig=go.Figure()
    fig.add_scatter(x=test.date,y=test.actual_sales,name='Test actual',line_color='#20518d')
    fig.add_scatter(x=test.date,y=test.predicted_sales,name='Test prediction',line=dict(color='#cc772c',dash='dot'))
    fig.add_scatter(x=future.date,y=future.upper_bound,line_width=0,showlegend=False,hoverinfo='skip')
    fig.add_scatter(x=future.date,y=future.lower_bound,line_width=0,fill='tonexty',fillcolor='rgba(8,127,118,.16)',name='Approx. 95% interval',hoverinfo='skip')
    fig.add_scatter(x=future.date,y=future.predicted_sales,name='Forecast',line_color='#087F76')
    chart(fig)
    st.caption('The shaded range estimates uncertainty for each day. Future observations are unavailable.')
    download(future.assign(store_id=store,item_id=item),'daily_forecast.csv')
elif page=='Inventory planner':
    heading('04  /  SIMULATION','Inventory planner','A shared budget covers all stores and includes fixed order fees. Review interval is seven days.')
    v=meta['defaults']
    with st.form('scenario'):
        a,b,c=st.columns(3)
        budget=a.number_input('Purchase budget (USD)',0.,value=float(v['budget']),step=500.)
        lead=b.number_input('Lead time in days',1,7,int(v['lead']))
        service=c.number_input('Service target (%)',50.,99.9,float(v['service'])*100,step=1.)
        days=a.number_input('Days of starting stock',0,365,int(v['opening_days']))
        unit=b.number_input('Unit cost (USD)',.01,value=float(v['unit_cost']))
        fee=c.number_input('Fee per order (USD)',0.,value=float(v['fee']))
        st.form_submit_button('Calculate purchases',type='primary')
    result=call('/optimize-inventory',dict(budget=budget,lead=lead,service=service/100,opening_days=days,unit_cost=unit,fee=fee))
    df=pd.DataFrame(result['plan']).sort_values(['early_shortage','deferred'],ascending=False)
    cards(('Requested units',result['requested']),('Recommended units',result['recommended']),
          ('Deferred units',result['requested']-result['recommended']),('Spend',f"${result['spend']:,.2f}"))
    st.caption(f"Arrival on {result['arrival']}. Early shortage means demand that may be missed before arrival. A regular shipment cannot cover it.")
    st.dataframe(df.round(2),hide_index=True,width='stretch')
    download(df,'purchase_plan.csv')
    st.caption('Stock is based on recent sales. Demand units receive four times the weight of buffer units. Change inputs and recalculate to compare scenarios.')
else:
    heading('05  /  EVALUATION','Model performance','Held-out results from the local notebook exports. Inventory figures use the original simulated policies.')
    scores=call('/model-performance')
    st.subheader('Delivery classification')
    d=scores['delivery']
    cards(('Average precision',pct(d['AP'])),('ROC AUC',f"{d['AUC']:.3f}"),('Precision',pct(d['precision'])),('Recall',pct(d['recall'])))
    st.subheader('Demand forecasting')
    f=scores['forecasting']
    cards(('MAE',f"{f['MAE']:.2f}"),('RMSE',f"{f['RMSE']:.2f}"),('WAPE',pct(f['WAPE'])),('Interval coverage',pct(f['coverage'])))
    st.subheader('Operating cost by policy')
    pol=pd.DataFrame(scores['policies'])
    fig=go.Figure()
    for k,color in [('holding_cost','#20518d'),('shortage_cost','#cc772c'),('order_cost','#087F76')]:
        fig.add_bar(x=pol.policy,y=pol[k],name=k.replace('_',' ').title(),marker_color=color)
    fig.update_layout(barmode='stack')
    chart(fig,'Simulated USD',280)
    st.dataframe(pol[['policy','fill_rate','lost_units','total_cost','savings_vs_fixed']].round(4),hide_index=True)
