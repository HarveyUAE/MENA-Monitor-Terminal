import json,sys,cv2,numpy as np
from tiles import *
G=json.load(open('ne_10m_admin_0_countries.geojson'))['features']+json.load(open('ne_10m_minor_islands.geojson'))['features']
AREAS={ # box w,s,e,n ; terrain zoom ; colour zoom ; output width
 'region':((26,9,70,41),7,6,2800),'gulf':((46.5,21.5,61,31.5),8,7,2200),
 'hormuz':((53.9,24.2,59.1,27.9),9,8,2000),'babelmandeb':((41.2,11.0,45.7,14.5),9,8,1900),'suez':((30.2,28.9,35.0,31.9),9,8,1900)}
def ramp(v,stops):
    k=[s[0] for s in stops]; return np.dstack([np.interp(v,k,[s[1][c] for s in stops]) for c in range(3)]).astype(np.float32)
H=lambda h:[int(h[i:i+2],16) for i in(4,2,0)] # BGR
def build(name):
    box,zt,zc,W=AREAS[name]; t=mosaic('t',box,zt).astype(np.float32); e=t[...,2]*256+t[...,1]+t[...,0]/256-32768
    Hh=round(W*e.shape[0]/e.shape[1]); e=cv2.resize(e,(W,Hh),interpolation=cv2.INTER_AREA)
    c=cv2.resize(mosaic('b',box,zc),(W,Hh),interpolation=cv2.INTER_CUBIC).astype(np.float32)/255
    mask=np.zeros((Hh*2,W*2),np.uint8); x0,y0=px(box[0],box[3],zt); x1,_=px(box[2],box[1],zt); k=W*2/(x1-x0)
    for f in G:
        g=f['geometry']; P=g['coordinates'] if g['type']=='MultiPolygon' else [g['coordinates']] if g['type']=='Polygon' else []
        for p in P:
            r=np.array(p[0])[:,:2]
            if r[:,0].max()<box[0] or r[:,0].min()>box[2] or r[:,1].max()<box[1] or r[:,1].min()>box[3]: continue
            q=np.array([px(a,b,zt) for a,b in r]); cv2.fillPoly(mask,[np.round((q-[x0,y0])*k).astype(np.int32)],255)
    m=cv2.resize(mask,(W,Hh),interpolation=cv2.INTER_AREA).astype(np.float32)[...,None]/255
    # light from the north-west; vertical scale grows with the area so plains still read
    mpp=(box[2]-box[0])*111000*.92/W; land=np.where(m[...,0]>.5,np.maximum(e,0),0); land=cv2.GaussianBlur(land,(0,0),.7)
    def shade(z,ex):
        gx=cv2.Sobel(z,cv2.CV_32F,1,0,ksize=3)/8/mpp*ex; gy=cv2.Sobel(z,cv2.CV_32F,0,1,ksize=3)/8/mpp*ex
        return (gx*.61+gy*.61+.5)/np.sqrt(gx*gx+gy*gy+1)/.5   # 1 on the flat
    hs=np.clip(shade(land,2.2 if mpp>1000 else 1.3 if mpp>300 else .9),.35,1.75)[...,None]
    d=np.where(m[...,0]<.5,np.maximum(-e,0),0); w=(m[...,0]<.5).astype(np.float32)
    if name=='region':   # no depth is published for the Caspian here
        cx=int((46-26)/44*W); cy=int(Hh*.16); reg=np.zeros_like(d); reg[:cy,cx:int((56-26)/44*W)]=1; d=np.where((reg>0)&(w>0),90,d)
    s=max(1.5,W/900); d=cv2.GaussianBlur(d,(0,0),s)/np.maximum(cv2.GaussianBlur(w,(0,0),s),.05) # keep the shore from bleeding into the depth
    sh=np.clip(shade(d*-1,1.2),.8,1.2)[...,None]
    # sea pixels in the colour picture must not darken the shore: fill the rim from the land behind it
    core=cv2.erode((m[...,0]>.5).astype(np.uint8),np.ones((3,3),np.uint8),iterations=max(2,round(700/mpp*1.6))); rim=(m[...,0]>.02)&(core==0)
    dark=(c.mean(2)<.16)&(c[...,0]>c[...,2]*.9); bad=rim&(dark|(c[...,0]>c[...,2])); good=((m[...,0]>.5)&~bad).astype(np.float32); sg=max(4,2600/mpp)
    fill=cv2.GaussianBlur(c*good[...,None],(0,0),sg)/np.maximum(cv2.GaussianBlur(good,(0,0),sg),.002)[...,None]; c=np.where(bad[...,None],np.clip(fill,0,1),c)
    grey=c.mean(2,keepdims=True); col=grey+(c-grey)*.62
    for th in('dark','light'):
        if th=='dark':
            L=(col*.50+np.array(H('2a2f33'),np.float32)/255*.30)*(.42+.58*hs)
            S=ramp(d,[(0,H('28525f')),(20,H('1f4657')),(60,H('19394b')),(120,H('132f41')),(400,H('0e2537')),(1500,H('0b1d2e')),(3500,H('081726'))])/255*sh
        else:
            L=(col*.55+np.array(H('efe6d6'),np.float32)/255*.52)*(.5+.5*hs)
            S=ramp(d,[(0,H('d3e6e8')),(20,H('c3dde3')),(60,H('b0d0db')),(120,H('9fc3d2')),(400,H('8db4c8')),(1500,H('7da6bd')),(3500,H('6f99b2'))])/255*sh
        o=(L*.80 if th=="dark" else L)*m+S*(1-m)*(.88 if th=="dark" else 1)
        if th=='dark':   # NASA night lights: towns, roads and the gas flares of the fields offshore
            n=cv2.resize(mosaic('n',box,min(8,zc)),(W,Hh),interpolation=cv2.INTER_CUBIC).astype(np.float32); l=np.clip((n[...,2]-48)/200,0,1)**1.15
            if mpp<400: l=cv2.GaussianBlur(l,(0,0),2.2)*.8
            o=o+l[...,None]*np.array([.30,.56,.80],np.float32)*(.36 if mpp>400 else .28)
        o=np.clip(o,0,1)
        cv2.imwrite(f'out/{name}-{th}.png',(o*255).astype(np.uint8))
        q=74
        cv2.imwrite(f'out/{name}-{th}.webp',(o*255).astype(np.uint8),[cv2.IMWRITE_WEBP_QUALITY,q])
        if name=='region':   # the copy that shows first, and the one phones keep
            cv2.imwrite(f'out/{name}-{th}-s.webp',cv2.resize((o*255).astype(np.uint8),(1500,round(1500*Hh/W)),interpolation=cv2.INTER_AREA),[cv2.IMWRITE_WEBP_QUALITY,70])
    print(name,W,Hh,round(mpp),[os.path.getsize(f'out/{name}-{t}.webp')//1024 for t in('dark','light')])
os.makedirs('out',exist_ok=True)
for n in sys.argv[1:] or AREAS: build(n)
