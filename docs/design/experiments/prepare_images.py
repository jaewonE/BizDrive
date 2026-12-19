import glob,os,re
from PIL import Image,ImageOps,ImageDraw
src=os.path.expanduser('~/Downloads/홈그라운드/참고 데이터/개발용/*')
ims=[]
for f in glob.glob(src):
    n=int(re.search(r'(\d+)-1',os.path.basename(f)).group(1))
    im=ImageOps.exif_transpose(Image.open(f)).convert('RGB'); im.thumbnail((1600,1600)); im.save(f'img/{n:02d}.jpg',quality=90); ims.append((n,im))
ims.sort(key=lambda x:x[0])
for part,chunk in enumerate([ims[:6],ims[6:]]):
    W=760;H=640;sheet=Image.new('RGB',(W*3,H*3 if len(chunk)>6 else H*2))
    for i,(n,im) in enumerate(chunk):
        t=im.copy(); t.thumbnail((W,H-24)); x,y=(i%3)*W,(i//3)*H; sheet.paste(t,(x,y+24)); ImageDraw.Draw(sheet).text((x+5,y+5),f'#{n}',fill='yellow')
    sheet.save(f'sheet{part}.jpg',quality=88)
