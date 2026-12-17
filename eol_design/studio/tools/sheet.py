import sys,glob
from PIL import Image
# sheet.py prefix cols x0 y0 x1 y1 [first last]  -> shots/dlg/sheet_prefix.png  (кроп нижней части)
pre=sys.argv[1]; cols=int(sys.argv[2]); box=tuple(int(v) for v in sys.argv[3:7])
fs=sorted(glob.glob('/mnt/project-files/eol_design/studio/shots/dlg/%s_[0-9]*.png'%pre))
if len(sys.argv)>8: fs=fs[int(sys.argv[7]):int(sys.argv[8])]
ims=[Image.open(f).crop(box) for f in fs]
w,h=ims[0].size; rows=(len(ims)+cols-1)//cols
S=Image.new('RGB',(cols*w,rows*h))
for i,im in enumerate(ims): S.paste(im,((i%cols)*w,(i//cols)*h))
o='/mnt/project-files/eol_design/studio/shots/dlg/sheet_%s.png'%pre; S.save(o); print(o,S.size,len(ims))
