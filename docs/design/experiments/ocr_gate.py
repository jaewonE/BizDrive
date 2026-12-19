# 1차 게이트 실험. 아래를 모두 만족해야 채택하고, 아니면 terra로 넘긴다.
#  - 정수 4~6자리 + km 후보가 1개
#  - 같은 글자나 가까운 곳에 TRIP·주행 가능 거리 표식이 없다 (자릿수보다 먼저 본다)
#  - ODO 라벨이 있거나 10,000 이상
#  - 후보 영역을 잘라 확대해 다시 읽은 값이 같다
# 사용: prepare_images.py로 img/를 만든 뒤 실행. --mock은 사진 없이 반례만 본다.
import glob,re,logging,sys
import numpy as np
from PIL import Image
from rapidocr import RapidOCR
logging.disable(logging.CRITICAL)
e=RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads":2,"Global.max_side_len":1600,"Global.log_level":"critical"})
GT={1:30357,2:4640,3:51728,5:17999,6:4461,7:147963,9:57472,10:57426,11:30252,12:136028,13:38100,14:38100,15:78019}
pat=re.compile(r'(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{4,6})(?![\d.,])\s*km(?![/a-z])',re.I)
lab=re.compile(r'odo|total|총\s*주행|누적',re.I)
neg=re.compile(r'trip|range|dte|구간|주행\s*가능|잔여|평균|avg',re.I)
def read(a):
    r=e(a); return list(zip(r.boxes if r.boxes is not None else [],r.txts or [],r.scores or []))
def nums(items,th=.9): return [(int(m.replace(',','')),np.array(b),t) for b,t,s in items if s>=th for m in pat.findall(t)]
def decide(a):
    it=read(a); c=nums(it); vals={v for v,_,_ in c}
    if len(vals)!=1: return None,f'candidates={vals}'
    v,b,t=c[0]
    if v<=0: return None,'zero'
    h=np.ptp(b[:,1]); x0,y0=b.min(0); x1,y1=b.max(0)
    near=lambda rx: bool(rx.search(t)) or any(rx.search(t2) and abs(np.array(b2)[:,1].mean()-b[:,1].mean())<3*h and abs(np.array(b2)[:,0].mean()-b[:,0].mean())<6*h for b2,t2,_ in it)
    if near(neg): return None,f'{v} near TRIP/range label'
    labeled=near(lab)
    if not labeled and v<10000: return None,f'{v} unlabeled <5 digits'
    p=int(h*1.0); cr=a[max(0,int(y0)-p):int(y1)+p,max(0,int(x0)-3*p):int(x1)+3*p]
    im=Image.fromarray(cr); im=im.resize((im.width*2,im.height*2),Image.LANCZOS)
    v2={x for x,_,_ in nums(read(np.array(im)),.8)}
    if v2!={v}: return None,f'{v} reread={v2}'
    return v,'labeled' if labeled else 'unlabeled'
def mock():
    global read
    box=lambda x,y,w=200,h=30: np.array([[x,y],[x+w,y],[x+w,y+h],[x,y+h]],float)
    cases=[('TRIP A 12345 km',[(box(50,50),'TRIP A 12345 km',.99)],None),('TRIP 1234 km',[(box(50,50),'TRIP 1234 km',.99)],None),
           ('TRIP 라벨이 위쪽에 따로',[(box(50,10),'TRIP B',.99),(box(50,50),'12345km',.99)],None),('주행 가능 거리',[(box(50,50),'주행 가능 거리 10250 km',.99)],None),
           ('ODO 4자리',[(box(50,50),'ODO 4640 km',.99)],4640),('라벨 없는 5자리',[(box(50,50),'57472km',.99)],57472),
           ('후보 2개',[(box(50,50),'57472km',.99),(box(50,200),'12345 km',.99)],None),('ODO 0000',[(box(50,50),'ODO 0000 km',.99)],None),('속도',[(box(50,50),'12000 km/h',.99)],None)]
    real=read; bad=0
    for name,items,want in cases:
        read=lambda a,i=items: i
        got,why=decide(np.zeros((300,400,3),np.uint8)); bad+=got!=want; print('PASS' if got==want else 'FAIL',name,'->',got,why)
    read=real; return bad
if __name__=='__main__':
    failed=mock()
    if '--mock' in sys.argv or failed: sys.exit(failed)
    ac=si=0
    for f in sorted(glob.glob('img/*.jpg')):
        n=int(f[-6:-4]); base=Image.open(f); out=[]
        for name,im in (('orig',base),('dim',base.point(lambda p:int(p*.45))),('rot4',base.rotate(4,resample=Image.BICUBIC)),('small',base.resize((base.width//2,base.height//2)))):
            v,why=decide(np.array(im)[:,:,::-1]); bad=v is not None and v!=GT[n]
            if name=='orig': ac+=v is not None
            si+=bad; out.append(f"{name}:{'ACC' if v else 'esc'}{'!!WRONG '+str(v) if bad else ''}({why})")
        print(n,' | '.join(out))
    print('orig accepted',ac,'silent errors over 52 runs',si)
