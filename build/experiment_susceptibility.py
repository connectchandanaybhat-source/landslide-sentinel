"""Reproduces the experiment in the paper (Section VI). Needs the raw folders used when it was run:
  ds/ (IMD NetCDF rainfall files, NASA catalog) and srtm/ (the two .hgt tiles), plus wayanad_inventory_clean.csv and terrain.py in the same folder.
Results it wrote are kept in ../raw/exp_*.csv. Uses scikit-learn models (gradient boosting, random forest, logistic regression).

Folders: IMD NetCDF files are read from ../raw/ds (override with the IMD_DIR environment variable); SRTM tiles are read
by terrain.py from ../raw; results are written to ../raw.

Note on model sizes: this experiment uses a 400-tree random forest on balanced samples (280 landslides + 280 random points,
five repeats). The web app (backend/geo.py) and the map-level check (build_data.py) use 300 trees on 280 + 1,400 points
with class weights. Using 300 or 400 trees gives the same spatial-block AUC (0.743)."""
import numpy as np, pandas as pd, sys, json, glob, os, re, warnings
warnings.filterwarnings('ignore')
HERE=os.path.dirname(os.path.abspath(__file__)); RAW=os.path.join(HERE,'..','raw')
IMD=os.environ.get('IMD_DIR',os.path.join(RAW,'ds'))
sys.path.insert(0,HERE)
import terrain as T
from scipy.spatial import Delaunay, cKDTree
from scipy.io import netcdf_file
from scipy.stats import mannwhitneyu
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import StratifiedKFold, GroupKFold
from sklearn.metrics import roc_auc_score, accuracy_score, precision_score, recall_score, f1_score
from sklearn.inspection import permutation_importance

D=T.derive()
inv=pd.read_csv(os.path.join(RAW,'wayanad_inventory_clean.csv'))
inv=inv.drop_duplicates(subset=['lat','lon']).reset_index(drop=True)
print('unique landslide points',len(inv))
# rainfall climatology per point (mean annual IMD rainfall, 2015-2025 excl 2020)
files={}
for f in sorted(glob.glob(os.path.join(IMD,'RF25_ind20*.nc'))):
    if os.path.getsize(f)==0 or ('(1)' in f and '2019' in f): continue
    files[int(re.search(r'ind(\d{4})',f).group(1))]=f
files[2024]=os.path.join(IMD,'RF25_ind2024_rfp25 (1).nc')
ann=[];
for y,f in sorted(files.items()):
    d=netcdf_file(f,mmap=False); ann.append(d.variables['RAINFALL'][:].sum(0)); lat=d.variables['LATITUDE'][:].copy(); lon=d.variables['LONGITUDE'][:].copy()
clim=np.mean(ann,0)
def rain_at(la,lo):
    i=np.abs(lat[None,:]-la[:,None]).argmin(1); j=np.abs(lon[None,:]-lo[:,None]).argmin(1)
    return clim[i,j]

pts=inv[['lat','lon']].values
hull=Delaunay(pts)
# metric-ish distance (deg->m)
def tree(p): return cKDTree(np.c_[p[:,0]*111000,p[:,1]*111000*np.cos(np.radians(11.7))])
treeP=tree(pts)
FEATS=['dem','slope','asp_sin','asp_cos','curv','relief','tpi']
def make_negatives(n,rng):
    out=[]
    while len(out)<n:
        la=rng.uniform(pts[:,0].min(),pts[:,0].max(),4000); lo=rng.uniform(pts[:,1].min(),pts[:,1].max(),4000)
        c=np.c_[la,lo]; inside=hull.find_simplex(c)>=0
        c=c[inside]
        d,_=treeP.query(np.c_[c[:,0]*111000,c[:,1]*111000*np.cos(np.radians(11.7))])
        c=c[d>300]
        s=T.sample(D,c[:,0],c[:,1]); c=c[s['dem']>0]
        out.extend(c.tolist())
    return np.array(out[:n])
def build(neg):
    sp=pd.DataFrame(T.sample(D,pts[:,0],pts[:,1])); sn=pd.DataFrame(T.sample(D,neg[:,0],neg[:,1]))
    X=pd.concat([sp,sn],ignore_index=True)[FEATS]
    X['rain']=rain_at(np.r_[pts[:,0],neg[:,0]],np.r_[pts[:,1],neg[:,1]])
    y=np.r_[np.ones(len(pts)),np.zeros(len(neg))].astype(int)
    la=np.r_[pts[:,0],neg[:,0]]; lo=np.r_[pts[:,1],neg[:,1]]
    return X,y,la,lo
MODELS={'Gradient boosting':lambda:HistGradientBoostingClassifier(max_depth=3,learning_rate=0.05,max_iter=200,random_state=0),
        'Random forest':lambda:RandomForestClassifier(n_estimators=400,min_samples_leaf=3,random_state=0,n_jobs=-1),
        'Logistic regression':lambda:make_pipeline(StandardScaler(),LogisticRegression(max_iter=2000))}
def oof(model_fn,X,y,splits):
    p=np.zeros(len(y))
    for tr,te in splits:
        m=model_fn().fit(X.iloc[tr],y[tr]); p[te]=m.predict_proba(X.iloc[te])[:,1]
    return p
def metr(y,p):
    yh=(p>=0.5).astype(int)
    return dict(auc=roc_auc_score(y,p),acc=accuracy_score(y,yh),prec=precision_score(y,yh),rec=recall_score(y,yh),f1=f1_score(y,yh))
rows=[]; imp_rows=[]; temp_rows=[]; desc=None
for seed in range(5):
    rng=np.random.default_rng(seed)
    neg=make_negatives(len(pts),rng)
    X,y,la,lo=build(neg)
    if seed==0:
        desc=[]
        for f in FEATS:
            a,b=X[f][y==1],X[f][y==0]
            desc.append((f,a.median(),b.median(),mannwhitneyu(a,b).pvalue))
    blocks=(np.floor(la/0.1).astype(int)*1000+np.floor(lo/0.1).astype(int))
    rs=list(StratifiedKFold(5,shuffle=True,random_state=seed).split(X,y))
    bs=list(GroupKFold(5).split(X,y,groups=blocks))
    for fs_name,cols in [('terrain',FEATS),('terrain+rain',FEATS+['rain'])]:
        for mn,fn in MODELS.items():
            for vn,sp in [('random',rs),('spatial block',bs)]:
                p=oof(fn,X[cols],y,sp); r=metr(y,p); r.update(seed=seed,features=fs_name,model=mn,validation=vn); rows.append(r)
    # permutation importance, gradient boosting, spatial blocks, terrain+rain
    for k,(tr,te) in enumerate(bs):
        m=MODELS['Gradient boosting']().fit(X.iloc[tr],y[tr])
        pi=permutation_importance(m,X.iloc[te],y[te],scoring='roc_auc',n_repeats=5,random_state=seed)
        for f,v in zip(X.columns,pi.importances_mean): imp_rows.append((seed,f,v))
    # temporal hold-out: test = 2018 landslides + equal number negatives
    yr=np.r_[inv.year.values,np.full(len(neg),np.nan)]
    pos18=np.where((y==1)&(yr==2018))[0]
    negidx=np.where(y==0)[0]; rng2=np.random.default_rng(100+seed); neg_te=rng2.choice(negidx,len(pos18),replace=False)
    te=np.r_[pos18,neg_te]; tr=np.setdiff1d(np.arange(len(y)),te)
    for fs_name,cols in [('terrain',FEATS),('terrain+rain',FEATS+['rain'])]:
        for mn,fn in MODELS.items():
            m=fn().fit(X.iloc[tr][cols],y[tr]); p=m.predict_proba(X.iloc[te][cols])[:,1]
            r=metr(y[te],p); r.update(seed=seed,features=fs_name,model=mn); temp_rows.append(r)
R=pd.DataFrame(rows); TR=pd.DataFrame(temp_rows); IM=pd.DataFrame(imp_rows,columns=['seed','feature','auc_drop'])
R.to_csv(os.path.join(RAW,'exp_cv_results.csv'),index=False); TR.to_csv(os.path.join(RAW,'exp_temporal_results.csv'),index=False); IM.to_csv(os.path.join(RAW,'exp_perm_importance_raw.csv'),index=False)
agg=R.groupby(['features','model','validation'])[['auc','acc','prec','rec','f1']].agg(['mean','std']).round(3)
print(agg.to_string())
print('\nTEMPORAL (test=2018 landslides)')
print(TR.groupby(['features','model'])[['auc','acc','rec','f1']].agg(['mean','std']).round(3).to_string())
print('\nPERM IMPORTANCE (AUC drop, GB, spatial blocks)')
print(IM.groupby('feature').auc_drop.agg(['mean','std']).sort_values('mean',ascending=False).round(3).to_string())
print('\nDESCRIPTIVE (landslide median vs non-landslide median, MWU p)')
for f,a,b,pv in desc: print(f,round(a,2),round(b,2),'%.2e'%pv)
print('n positives',len(pts),'n negatives per draw',len(pts),'2018 test positives',len(pos18))
