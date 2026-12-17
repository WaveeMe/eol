import sys
from PIL import Image
# cmp.py out cols file1 file2 ... (кроп слоя: нижняя центральная часть сцены)
out=sys.argv[1]; cols=int(sys.argv[2]); fs=sys.argv[3:]
ims=[Image.open(f) for f in fs]; W,H=ims[0].size
box=(W//2-380,H-48-260,W//2+380,H-24)
cr=[i.crop(box) for i in ims]; w,h=cr[0].size
S=Image.new('RGB',(w*cols,h*((len(cr)+cols-1)//cols)))
for i,c in enumerate(cr): S.paste(c,((i%cols)*w,(i//cols)*h))
S.save(out); print(out,S.size)
