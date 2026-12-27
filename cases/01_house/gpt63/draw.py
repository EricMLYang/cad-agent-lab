import ezdxf, math
from ezdxf.enums import TextEntityAlignment as Align
from collections import Counter
from shapely.geometry import box
from shapely.ops import unary_union
d=ezdxf.new('R2018',units=4)
m=d.modelspace()
W,C,D,V,S,F,G,H,M,T,R,P,E,B='A-WALL A-COLS A-DOOR A-WIND A-STRS A-FURN S-GRID G-HATC G-DIMS G-TEXT G-FRAM G-VPRT C-EXST G-SECT'.split()
for name,pat in [('CENTER',[2000,1300,-200,300,-200]),('DASHED',[450,300,-150]),('DIVIDE',[1200,700,-150,25,-75,25,-225])]:
 d.linetypes.add(name,pattern=pat)
for l,w,c in zip([W,C,D,V,S,F,G,H,M,T,R,P,E,B,'C-TOPO','C-TOPO-MAJR','C-BNDY','C-STRC','C-CNTR','C-WATR','C-RBAR'],[50,50,25,25,25,13,13,9,18,18,50,9,18,30,13,30,50,50,13,18,35],[7,7,154,154,154,8,8,9,7,7,7,8,8,174,8,8,7,7,8,154,7]):
 d.layers.add(l,color=c,lineweight=w,linetype={G:'CENTER',E:'DASHED','C-BNDY':'DIVIDE','C-CNTR':'CENTER'}.get(l,'Continuous'),plot=l!=P)
d.styles.add('JH',font='msjh.ttc')
d.dimstyles.new('ARCH',dxfattribs=dict(dimtxt=220,dimasz=100,dimgap=55,dimdec=0,dimtxsty='JH',dimexe=100,dimexo=60,dimtad=1,dimclrd=256,dimclre=256,dimclrt=256))
a=m;o=0
def at(l):return dict(layer=l)
def p(x,y):return x+o,y
def line(l,x,y,X,Y):a.add_line(p(x,y),p(X,Y),dxfattribs=at(l))
def poly(l,q,fill=False):
 q=[p(*i) for i in q];a.add_lwpolyline(q,close=True,dxfattribs=at(l))
 if fill:
  h=a.add_hatch(color=256,dxfattribs=at(H));h.set_pattern_fill('ANSI31',scale=32,color=256);h.paths.add_polyline_path(q,is_closed=True)
def rect(l,x,y,X,Y,f=False):poly(l,[(x,y),(X,y),(X,Y),(x,Y)],f)
def circ(l,x,y,r):a.add_circle(p(x,y),r,dxfattribs=at(l))
def txt(x,y,s,h=250,l=T,tag='',rot=0,width=.8):
 kw=dict(layer=l,style='JH',height=h,width=width,rotation=rot)
 e=a.add_attdef(tag,insert=p(x,y),text=s,dxfattribs=kw) if tag else a.add_text(s,dxfattribs=kw)
 e.set_placement(p(x,y),align=Align.MIDDLE_CENTER)
def ins(l,n,x,y,r=0,**vals):
 e=a.add_blockref(n,p(x,y),dxfattribs=dict(layer=l,rotation=r))
 if vals:e.add_auto_attribs(vals)
 return e
def dim(x,y,X,Y,b,vert=False):
 z=a.add_linear_dim(base=p(b,y) if vert else p(x,b),p1=p(x,y),p2=p(X,Y),angle=90 if vert else 0,dimstyle='ARCH',dxfattribs=at(M))
 z.render()
 for ent in z.dimension.get_geometry_block():
  ent.dxf.layer=M;ent.dxf.color=256
def arrow(l,x,y,X,Y):
 line(l,x,y,X,Y);u=math.atan2(Y-y,X-x)
 for k in [-.42,.42]:line(l,X,Y,X-190*math.cos(u+k),Y-190*math.sin(u+k))
a=d.blocks.new('GRID_ID');circ(G,0,0,375);txt(0,0,'',235,G,'ID')
a=d.blocks.new('LEVEL');poly(T,[(-150,180),(150,180),(0,0)]);line(T,-160,180,2200,180);txt(1100,380,'',230,T,'LEVEL')
a=d.blocks.new('NORTH');poly(B,[(0,850),(-340,-540),(0,-310),(340,-540)]);line(B,0,850,0,-310);txt(0,1170,'N',300,B)
a=d.blocks.new('CUT');circ(B,0,0,320);txt(0,0,'',275,B,'ID');arrow(B,320,0,900,0)
spec={'D1':(1200,2300,0,'玄關','單扇平開'),'D2':(1000,2100,0,'臥室、孝親房','單扇平開'),'D3':(1000,2100,0,'浴室','單扇平開'),'W1':(1800,1500,900,'客廳、臥室','雙扇橫拉'),'W2':(1500,1200,1100,'廚房','雙扇橫拉'),'W3':(900,650,1650,'浴室','霧玻璃橫拉')}
for n,(w,*_) in spec.items():
 for hand in ([1,-1] if n[0]=='D' else [1]):
  a=d.blocks.new(n+('R' if hand<0 else 'L'))
  if n[0]=='D':
   x=0 if hand>0 else w
   rect(D,x,0,x+hand*45,w);a.add_arc((x,0),w,0 if x==0 else 90,90 if x==0 else 180,dxfattribs=at(D))
   txt(w/2,-245,'',205,D,'ID')
  else:
   rect(V,0,0,w,150);line(V,0,75,w,75);line(V,w/2,0,w/2,150);txt(w/2,-260,'',205,V,'ID')
def room(x,y,s,num):
 txt(x,y+165,s,230);txt(x,y-155,num+' m²',205)
def bed(x,y,w):
 rect(F,x,y,x+w,y+2000);line(F,x,y+1480,x+w,y+1480)
 for i in range(2 if w>1300 else 1):
  X=x+130+i*750;rect(F,X,y+1560,X+590,y+1900)
def sink(x,y):
 rect(F,x,y,x+600,y+450);rect(F,x+80,y+75,x+520,y+350);circ(F,x+300,y+215,33)
def bath(y):
 rect(F,7950,y,8850,y+900);line(F,7950,y,8850,y+900);line(F,8850,y,7950,y+900)
 sink(6495,y+1500);rect(F,8200,y+1470,8650,y+1900);circ(F,8425,y+1470,225)
def axes():
 for i,y in enumerate(range(0,12001,4000)):
  line(G,-900,y,10000,y);ins(G,'GRID_ID',10375,y,ID='Y'+str(i+1))
  if i:dim(0,y-4000,0,y,-1450,True)
 dim(0,0,0,12000,-2200,True)
 for i,x in enumerate([0,4500,9000]):
  line(G,x,-650,x,13000);ins(G,'GRID_ID',x,13375,ID='X'+str(i+1))
  if i:dim(x-4500,12000,x,12000,14300)
 dim(0,12000,9000,12000,15050)
 ins(B,'NORTH',11600,13000)
 for y in [-1650,13200]:ins(B,'CUT',1350,y,ID='A')
 for y,Y in [(-1330,370),(11700,12880)]:line(B,1350,y,1350,Y)
counts=[]
for floor in [1,2]:
 a=m;o=(floor-1)*40000;axes();counts.append(Counter())
 cols=[];cuts=[];walls=[box(0,0,9000,12000).difference(box(150,150,8850,11850))]
 for x in [0,4300,8600]:
  for y in [0,3800,7800,11600]:
   cols.append(box(x,y,x+400,y+400));rect(C,x,y,x+400,y+400,True)
 def wall(*args):walls.append(box(*args))
 def op(n,x,y,r=0,hand=1,t=120):
  w=spec[n][0];counts[-1][n]+=1
  u,v=[(1,0),(0,1),(-1,0),(0,-1)][r//90]
  cuts.append(box(x,y,x+w*u-t*v,y+w*v+t*u))
  ref=ins(D if n[0]=='D' else V,n+('L' if hand>0 else 'R'),x,y,r,ID=n)
  att=ref.attribs[0]

  if r==180:
   att.dxf.rotation=0
   if n=='D2':att.set_placement(p(x-w/2,y+500),align=Align.MIDDLE_CENTER)
  if r==270:att.dxf.rotation=90
 def win(n,x,y,r=0):op(n,x,y,r,t=150)
 wall(150,5400,330,5520);wall(150,9070,330,9190);wall(330,5400,450,9190);wall(2850,5400,2970,9190);wall(450,9070,2850,9190)
 wall(6360,5400,6480,8020);wall(6360,5400,8850,5520);wall(6360,7900,8850,8020)
 op('D3',6360,6900,270,-1);win('W3',9000,6850,90);bath(5520)
 room(7650,7150,'浴室' if floor==1 else '共用浴室','5.62')
 win('W1',1150,0);win('W1',0,3200,270)
 for i in range(10):
  y=5400+280*i;line(S,450,y,1600,y);line(S,1700,y,2850,y)
 rect(S,1600,5400,1700,7920)
 x,X=(1025,2275) if floor==1 else (2275,1025)
 line(S,x,5510,x,8430);line(S,x,8430,X,8430);arrow(S,X,8430,X,5510)
 txt(1650,8760,('上' if floor==1 else '下')+'  10 + 10 級',215)
 if floor==1:
  wall(4900,7900,5020,11850);wall(4900,7900,6480,8020)
  op('D2',5200,7900);op('D1',6300,0,0,-1,150)
  win('W2',2700,12000,180);win('W1',7850,12000,180)
  bed(7160,9510,1500);rect(F,5020,10500,5620,11850)
  room(6240,10000,'孝親房','14.56')
  rect(F,150,11250,4210,11850);sink(2010,11320)
  for i in [790,1160]:circ(F,i,11550,130)
  rect(F,150,9360,750,11250);room(2430,10170,'廚房','12.47')
  rect(F,3100,5450,3960,6780)
  for y in [5550,6210]:rect(F,3960,y,4340,y+430)
  room(3650,7290,'餐廳','8.03')
  rect(F,600,900,1450,3400)
  for y in [1040,1780,2520]:rect(F,760,y,1380,y+700)
  rect(F,1920,1460,2510,2780);rect(F,4710,1290,5090,3040)
  room(3590,2230,'客廳','23.27');room(7110,2110,'玄關','8.06')
  rect(F,8430,540,8850,2670)
  for y in [0,-900,-1200,-1500]:line(S,6000,y,7800,y)
  for x in [6000,7800]:line(S,x,0,x,-1500)
  arrow(S,6900,-1380,6900,-530)
 else:
  wall(150,3650,8850,3770);wall(4440,150,4560,3650)
  op('D2',3980,3770,180,1);op('D2',6040,3770,180,-1)
  win('W1',5900,0);win('W1',0,11500,270)
  wall(2970,5400,6480,5520);op('D2',3640,5400)
  wall(6360,8020,6480,10220);wall(6360,10100,8850,10220)
  op('D3',6360,9280,270,-1);win('W3',9000,8820,90);bath(8020)
  room(7660,9480,'主衛浴','4.88')
  bed(540,1260,1100);bed(7520,1260,1100)
  for x in [2090,5330]:rect(F,x,150,x+1370,760);rect(F,x+450,760,x+900,1150)
  room(2470,2070,'臥室一','14.98');room(6490,2070,'臥室二','14.98')
  room(5480,4760,'走道','13.82')
  bed(4750,9570,1500);rect(F,7000,11180,8550,11850);rect(F,2970,6420,3510,7480)
  room(3760,8930,'主臥室','32.63')
 for shape in getattr((g:=unary_union(walls).difference(unary_union(cols+cuts))),'geoms',[g]):
  poly(W,list(shape.exterior.coords)[:-1])
  for hole in shape.interiors:poly(W,list(hole.coords)[:-1])
# Section drawn in station coordinates, then reflected for the eastward view.
o=80000
before=set(e.dxf.handle for e in m)
def slab(x,y,X,Y):rect(W,x,y,X,Y,True)
line(E,-2300,-450,14400,-450)
for x,X,y in [(0,12000,0),(0,5400,3400),(9070,12000,3400),(0,12000,6600)]:slab(x,y-150,X,y)
for x in [0,11850]:
 X=x+150
 slab(x,6600,X,7700)
 for base in [0,3400]:
  if x and base:slab(x,base,X,6450);continue
  low,high=(1100,2300) if x else (900,2400)
  slab(x,base,X,base+low);slab(x,base+high,X,base+3050 if base else 3250)
  rect(V,x+40,base+low,x+110,base+high)
slab(3650,3400,3770,6450)
for y,Y in [(0,3250),(3400,6450)]:slab(9070,y,9190,Y)
slab(7920,1550,9070,1700)
q=[(5400,0)]
for i in range(10):
 x=5400+280*i;y=170*(i+1);q.append((x,y))
 if i<9:q.append((x+280,y))
q.extend([(7920,1550),(7920,1380),(5640,0)])
poly(S,q,True)
for i in range(10):
 x=7920-280*i;y=1700+170*i
 line(S,x,y,x,y+170)
 if i<9:line(S,x,y+170,x-280,y+170)
line(S,5400,3250,7920,1720)
for y,Y in [(1070,2600),(4300,2770)]:
 line(S,5400,y,7920,Y)
 for j in [0,3,6,9]:
  x=5400+280*j;h=y+(Y-y)*j/9;line(S,x,h,x,h-900)
line(S,7920,2600,9070,2600)
rect(F,900,0,3400,700);rect(F,1260,3400,3260,3920)
rect(F,150,3400,760,4150)
rect(F,11250,0,11850,880);rect(F,9570,3400,11570,3920)
from ezdxf import transform
transform.inplace([e for e in m if e.dxf.layer in [W,H,E,S,F,V] and (e.dxf.handle not in before)],ezdxf.math.Matrix44.chain(ezdxf.math.Matrix44.scale(-1,1,1),ezdxf.math.Matrix44.translate(172000,0,0)))
for i,x in enumerate(range(0,12001,4000)):
 line(G,x,-1100,x,8900);ins(G,'GRID_ID',x,9275,ID='Y'+str(4-i))
 if i:dim(x-4000,-900,x,-900,-1700)
dim(0,-900,12000,-900,-2400)
for y,label in [(0,'1F  ±0.00'),(3400,'2F  +3.40'),(6600,'RF  +6.60'),(7700,'TOP  +7.70'),(-450,'GL  -0.45')]:
 x=12500 if y>=0 else -4540
 line(T,12000 if y>=0 else 0,y,x,y);ins(T,'LEVEL',x,y,LEVEL=label)
for y,Y in [(0,3400),(3400,6600),(6600,7700)]:dim(0,y,0,Y,-1150,True)
dim(0,0,0,7700,-1940,True)
dim(2930,3400,4080,3400,5060);dim(4080,3400,6600,3400,5060)
for x,y,s in [(1470,1650,'廚房'),(1470,5020,'主臥室'),(7160,4600,'走道'),(10250,2220,'客廳'),(10250,5500,'臥室一'),(5260,5600,'樓梯間'),(5930,2050,'10R'),(5070,3880,'10R'),(3480,1260,'+1.70')]:txt(x,y,s,220)
# Door and window register
o=120000
edges=[0,2800,6700,10500,14300,17400,19500,21600,23700,28500,35500]
for x in edges:line(M,x,0,x,16600)
for y in [0,2500,5000,7500,10000,12500,15000,16600]:line(M,0,y,35500,y)
def row(y,ls,h=285):
 for x,X,s in zip(edges,edges[1:],ls):txt((x+X)/2,y,str(s),h)
row(15800,['編號','立面示意','洞口寬','洞口高','窗台高','一樓','二樓','合計','位置','開啟方式'])
for i,(n,(w,h,s,place,typ)) in enumerate(spec.items()):
 y=13750-i*2500;c,b=[z[n] for z in counts]
 row(y,[n,'',w,h,s,c,b,b+c,place,typ])
 x=4750-w*.39;Y=y-935+s*.78;X=x+w*.78;Z=Y+h*.78
 line(F,3480,y-935,6020,y-935);l=D if not s else V
 rect(l,x,Y,X,Z);rect(l,x+55,Y+55,X-55,Z-55)
 if s:line(l,4750,Y,4750,Z);arrow(l,x+110,(Y+Z)/2,4640,(Y+Z)/2)
 else:line(F,X,Y,x,(Y+Z)/2);line(F,x,(Y+Z)/2,X,Z);circ(l,X-130,Y+780,40)
# A3 borders
a=d.blocks.new('SHEET');o=0
rect(R,9,9,411,288);line(R,9,37,411,37)
for x in [105,210,252,295,334,370]:line(R,x,9,x,37)
for x,t,val in [(57,'圖名','TITLE'),(231,'比例','SCALE'),(273,'單位','UNIT'),(314,'日期','DATE'),(352,'版次','REV'),(390,'圖號','NO')]:
 txt(x,31,t,2.5,R);txt(x,20,'',5 if val in ['TITLE','NO'] else 3,R,val)
for x,t,key in [(131,'設計','DESIGN'),(183,'審核','CHECK')]:
 txt(x,31,t,2.5,R);txt(x,20,'',3,R,key)
line(R,157,9,157,37)
for i,n in enumerate(['一樓平面圖','二樓平面圖','A-A 剖面圖','門窗表']):
 k='A-0'+str(i+1);name=k+' '+n
 if i==0:d.layouts.rename('Layout1',name)
 a=d.layouts.get(name) if not i else d.layouts.new(name)
 a.page_setup(size=(420,297),margins=(0,0,0,0),units='mm')
 for vp in a.query('VIEWPORT'):vp.dxf.layer=P
 ins(R,'SHEET',0,0,TITLE=n,NO=k,UNIT='mm',DATE='2026.12.27',REV='P1',SCALE='1:100' if i<3 else 'NTS',DESIGN='',CHECK='')
 txt(62,273,'自用住宅   /   RC   •   建築初稿',3.4)
 txt(355,273,'初稿，未經技師或建築師審核',3,B)
 line(R,19,264,401,264)
 center,size,view=[((145,157),(241,201),(4800,6600)),((145,157),(241,201),(44800,6600)),((145,157),(260,195),(85500,3500)),((210,163),(374,180),(137750,8300))][i]
 vp=a.add_viewport(center=center,size=size,view_center_point=view,view_height=size[1]*100,dxfattribs=at(P));vp.dxf.flags=16384
 txt(145 if i<3 else 210,52 if i<3 else 62,k+'    /    '+n,4)
 if i==3:
  txt(210,47,'洞口及窗台尺寸以 mm 計，窗台由各層完成面起算。立面僅示意，開向依平面。D3 完工淨寬須達 800 mm。',2.5)
  continue
 groups=[
 [('客廳','23.27'),('玄關','8.06'),('餐廳 + 廚房','20.50'),('孝親房','14.56'),('浴室','5.62')],
 [('主臥室','32.63'),('主衛浴','4.88'),('臥室一 / 二','各 14.98'),('共用浴室','5.62'),('走道','13.82')],
 [('室外地盤','−0.45'),('一樓完成面','±0.00'),('二樓完成面','+3.40'),('屋頂完成面','+6.60'),('女兒牆頂','+7.70')]][i]
 line(R,275,61,275,245)
 txt(336,236,'室內淨面積   /   m²' if i<2 else '相對高程   /   m',3.6,B)
 for j,(label,val) in enumerate(groups):
  y=217-j*14;line(M,287,y+7,391,y+7);txt(310,y,label,2.7);txt(372,y,val,2.7)
 line(M,287,154,391,154)
 txt(337,138,'設計註記',3.5,B)
 for j,t in enumerate([['南側入口設三級，每級高 150。','孝親房與浴室共用東側通道。','D3 完工淨寬至少 800。'],['走道最窄處淨寬 1,200。','主衛浴僅由主臥室進入。','梯口及樓板開口須複核。'],['剖向朝東，近跑剖切、遠跑投影。','樓板厚 150，平台高程 +1.70 m。','踏面深 280，梯段寬 1,150。']][i]+['樓高 3,400，暫採 20 級 × 170。','原訂 18 級超高，級數待確認。']):
  txt(338,121-12*j,t,2.5)
d.set_modelspace_vport(height=50000,center=(76000,7000))
for b in d.blocks:
 for e in b:
  if e.dxf.layer=="0" and e.dxftype()=="SOLID":e.dxf.layer=M;e.dxf.color=256
d.header["$PSLTSCALE"]=0
d.saveas('output.dxf')
print(counts)
