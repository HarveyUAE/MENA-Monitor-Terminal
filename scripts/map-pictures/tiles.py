import math,os,sys,concurrent.futures as cf,urllib.request,cv2,numpy as np
TERR="https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
BM="https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_NextGeneration/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg"
NL="https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_CityLights_2012/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg"
def px(lon,lat,z):
    n=256*2**z; return (lon+180)/360*n,(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n
def tile(a):
    url,p=a
    if not os.path.exists(p):
        for i in range(4):
            try: d=urllib.request.urlopen(url,timeout=40).read(); open(p,'wb').write(d); break
            except Exception as e: err=e
        else: print('fail',url,err); return None
    return cv2.imread(p)
def mosaic(kind,box,z):
    w,s,e,n=box; x0,y0=px(w,n,z); x1,y1=px(e,s,z); X0,Y0,X1,Y1=int(x0//256),int(y0//256),int(x1//256),int(y1//256)
    T=[(x,y) for y in range(Y0,Y1+1) for x in range(X0,X1+1)]; os.makedirs('cache',exist_ok=True)
    U={'t':TERR,'b':BM,'n':NL}[kind]
    with cf.ThreadPoolExecutor(16) as ex: im=list(ex.map(tile,[(U.format(z=z,x=x,y=y),f'cache/{kind}{z}_{x}_{y}') for x,y in T]))
    out=np.zeros(((Y1-Y0+1)*256,(X1-X0+1)*256,3),np.uint8)
    for (x,y),i in zip(T,im):
        if i is not None: out[(y-Y0)*256:(y-Y0+1)*256,(x-X0)*256:(x-X0+1)*256]=i
    return out[int(y0-Y0*256):int(y1-Y0*256),int(x0-X0*256):int(x1-X0*256)]
