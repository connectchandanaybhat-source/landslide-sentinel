import os, numpy as np, pandas as pd
_RAW=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','raw')
from scipy import ndimage as ndi
def load():
    a=np.fromfile(os.path.join(_RAW,'N11E075.hgt'),dtype='>i2').reshape(3601,3601).astype('float32')
    b=np.fromfile(os.path.join(_RAW,'N11E076.hgt'),dtype='>i2').reshape(3601,3601).astype('float32')
    full=np.hstack([a,b[:,1:]])          # lat 12->11 (rows), lon 75->77 (cols)
    return full
LAT0,LON0,RES=12.0,75.0,1/3600
def rc(lat,lon): return (LAT0-lat)/RES,(lon-LON0)/RES
def derive():
    full=load()
    r0,r1=int(0.0/RES),int(0.75/RES)      # lat 12.0 -> 11.25
    c0,c1=int(0.65/RES),int(1.55/RES)     # lon 75.65 -> 76.55
    dem=full[r0:r1,c0:c1].copy()
    lat_c=11.6
    dy=30.87; dx=30.87*np.cos(np.radians(lat_c))
    sm=ndi.gaussian_filter(dem,1)
    gy,gx=np.gradient(sm,dy,dx)
    slope=np.degrees(np.arctan(np.hypot(gx,gy)))
    aspect=np.arctan2(-gx,gy)           # radians
    gyy=np.gradient(gy,dy,axis=0); gxx=np.gradient(gx,dx,axis=1)
    curv=-(gxx+gyy)*100                  # +ve convex ridge, -ve concave
    relief=ndi.maximum_filter(dem,7)-ndi.minimum_filter(dem,7)
    tpi=dem-ndi.uniform_filter(dem,21)
    return dict(dem=dem,slope=slope,asp_sin=np.sin(aspect),asp_cos=np.cos(aspect),curv=curv,relief=relief,tpi=tpi,r0=r0,c0=c0)
def sample(D,lat,lon):
    r=np.clip(np.round((LAT0-lat)/RES-D['r0']).astype(int),0,D['dem'].shape[0]-1)
    c=np.clip(np.round((lon-LON0)/RES-D['c0']).astype(int),0,D['dem'].shape[1]-1)
    return {k:D[k][r,c] for k in ['dem','slope','asp_sin','asp_cos','curv','relief','tpi']}
