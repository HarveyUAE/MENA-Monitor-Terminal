# Country shapes and land borders in the map's own grid: x = (lon-26)*100, y = Mercator degrees below 41N, times 100.
import json,math,sys,cv2,numpy as np
M=lambda la: math.degrees(math.asinh(math.tan(math.radians(la)))); T=M(41)
W=lambda p:[(p[0]-26)*100,(T-M(max(5,min(60,p[1]))))*100]
def path(r,eps,close):
    q=np.array([W(p) for p in r],np.float32); q=cv2.approxPolyDP(q.reshape(-1,1,2),eps,close).reshape(-1,2); q=np.round(q).astype(int)
    out=[];last=None
    for x,y in q:
        if last is None: out.append(f'M{x} {y}l')
        elif (x,y)!=last: out.append(f'{x-last[0]} {y-last[1]}')
        last=(x,y)
    if len(out)<2: return ''
    return (out[0]+' '.join(out[1:])).replace(' -','-')+('z' if close else '')
IDS={'IRN':'IR','SAU':'SA','ARE':'AE','IRQ':'IQ','KWT':'KW','QAT':'QA','BHR':'BH','OMN':'OM','YEM':'YE'}
st={}
for f in json.load(open('ne_10m_admin_0_countries.geojson'))['features']:
    i=IDS.get(f['properties']['ADM0_A3'])
    if not i: continue
    g=f['geometry']; P=g['coordinates'] if g['type']=='MultiPolygon' else [g['coordinates']]; d='';box=[9e9,9e9,-9e9,-9e9]
    for p in P:
        q=np.array([W(a) for a in p[0]],np.float32)
        if cv2.contourArea(q)<(6 if i!='BH' else 1): continue
        if i!='YE' or q[:,0].min()<2700: box=[min(box[0],q[:,0].min()),min(box[1],q[:,1].min()),max(box[2],q[:,0].max()),max(box[3],q[:,1].max())]
        d+=''.join(path(r,1.2,True) for r in p if cv2.contourArea(np.array([W(a) for a in r],np.float32))>1)
    st[i]={'d':d,'box':[round(float(v)) for v in box]}
b=''
for f in json.load(open('borders.geojson'))['features']:
    g=f['geometry']
    for l in (g['coordinates'] if g['type']=='MultiLineString' else [g['coordinates']]):
        a=np.array(l)
        if a[:,0].max()<26 or a[:,0].min()>70 or a[:,1].max()<9 or a[:,1].min()>41: continue
        b+=path(l,1.2,False)
json.dump({'source':'Natural Earth 1:10m','states':st,'borders':b},open('out/shapes.json','w'),separators=(',',':'))
print({k:(len(v['d']),v['box']) for k,v in st.items()},len(b))
