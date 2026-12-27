import csv,math,ezdxf
from ezdxf.enums import TextEntityAlignment as A
from shapely.geometry import LineString
from scipy.optimize import brentq
d=ezdxf.new('R2018',units=6)
d.header['$MEASUREMENT']=1
d.header['$PSLTSCALE']=0
d.styles.new('JH',dxfattribs={'font':'msjh.ttc'})
d.styles.get('Standard').dxf.font='msjh.ttc'
for name,pat in [('DASHED',[2.5,1.7,-.8]),('CENTER',[5,3,-.75,.5,-.75])]:
 d.linetypes.add(name,pattern=pat)
F,T,G,S,R,W,E,C,H,L,V='G-FRAM G-TEXT G-DIMS C-STRC C-RBAR C-WATR C-EXST C-CNTR G-HATC G-RULE G-VPRT'.split()
for l,col,w in [(F,7,50),(T,7,18),(G,7,18),(S,7,50),(R,14,35),(W,154,18),(E,32,18),(C,7,13),(H,8,9),(L,8,13),(V,8,9),('C-RBNK',94,18),('C-GRND',8,18),('C-PC',7,25),('G-HEAD',156,25)]:
 d.layers.add(l,color=col,lineweight=w,linetype='CENTER' if l==C else 'DASHED' if l in [W,E,'C-RBNK','C-GRND'] else 'Continuous',plot=l!=V)
m=d.modelspace()
def space(a,k=1,x=0,y=0):
 global b,u,ox,oy
 b,u,ox,oy=a,k,x,y
def p(x,y):return ox+x*u,oy+y*u
def path(points,l=T,close=False,ls=1):
 return b.add_lwpolyline([p(*pt) for pt in points],close=close,dxfattribs={'layer':l,'ltscale':u*ls})
def line(x,y,X,Y,l=T,ls=1):path([(x,y),(X,Y)],l,False,ls)
def box(x,y,X,Y,l=L):path([(x,y),(X,y),(X,Y),(x,Y)],l,True)
align={'c':A.MIDDLE_CENTER,'l':A.MIDDLE_LEFT,'r':A.MIDDLE_RIGHT}
def tx(x,y,s,h=2.5,a='c',l=T,rot=0,attr=False):
 kw=dict(layer=l,style='JH',height=h*u,rotation=rot,width=.86)
 t=b.add_attdef(s,p(x,y),dxfattribs=kw) if attr else b.add_text(s,dxfattribs=kw)
 t.set_placement(p(x,y),align=align[a])
def circle(x,y,r,l=T):b.add_circle(p(x,y),r*u,dxfattribs={'layer':l})
def insert(n,x,y,vals={},k=1,l=T):
 ref=b.add_blockref(n,p(x,y),dxfattribs=dict(layer=l,xscale=u*k,yscale=u*k,zscale=u*k))
 if vals:ref.add_auto_attribs(vals)
def arrow(x,y,ang=0,l=T):
 t=math.radians(ang)
 path([(x-4*math.cos(t+i),y-4*math.sin(t+i)) for i in [-.32,0,.32]][:1]+[(x,y),(x-4*math.cos(t+.32),y-4*math.sin(t+.32))],l)
def head(x,y,s):
 line(x,y-2.5,x,y+2.5,'G-HEAD')
 tx(x+4,y,s,3.2,'l','G-HEAD')
space(d.blocks.new('SHEET'))
box(6,6,414,32,F)
for x in [119,226,274,322,351,380]:line(x,6,x,32,F)
line(226,19,380,19,L)
tx(12,24,'排水溝改善工程',4,'l')
tx(12,13,'初稿，未經技師或建築師審核',2.5,'l')
for x,y,s in [(229,26,'比例'),(229,13,'單位'),(277,26,'日期'),(277,13,'版次'),(336,26,'設計'),(365,26,'審核'),(397,26,'圖號')]:
 tx(x,y,s,2.3,'l' if x<300 else 'c')
for x,y,s,h in [(172,19,'TITLE',5),(257,26,'SCALE',2.2),(257,13,'UNIT',2.5),(306,26,'DATE',2.4),(306,13,'REV',2.5),(397,15,'NO',4.5)]:tx(x,y,s,h,attr=True)
space(d.blocks.new('NORTH'))
circle(0,0,8)
path([(-4,-7),(0,12),(4,-7),(0,-4)],T,True)
line(0,-4,0,12)
tx(0,18,'N',4)
space(d.blocks.new('LEVEL'))
path([(-2,3),(0,0),(2,3)],T,True)
line(-3,3,20,3)
tx(9,6,'EL',2.2,attr=True)
space(d.blocks.new('PROFILE_EL'))
tx(0,0,'VALUE',2.3,attr=True)
def sheet(i,title,scale,k,x,y):
 name=f'C-0{i} '+title
 if i==1:d.layouts.rename('Layout1',name)
 a=d.layouts.get(name) if i==1 else d.layouts.new(name)
 a.page_setup(size=(420,297),margins=(0,0,0,0),units='mm')
 space(a)
 path([(6,32),(6,291),(414,291),(414,32)],F)
 insert('SHEET',0,0,dict(TITLE=title,SCALE=scale,UNIT='m',DATE='2026-12-27',REV='A',NO=name[:4]),l=F)
 vp=a.add_viewport(center=(210,161),size=(407,257),view_center_point=(x+210*k,y+161*k),view_height=257*k,dxfattribs={'layer':V})
 vp.dxf.flags |= 16384
 space(m,k,x,y)
data=[list(map(float,r)) for r in list(csv.reader(open('survey.csv')))[1:]]
def sta(i):return f'0K+{20*i:03d}'
sheet(1,'平面圖','1:500',.5,251292.764,2751732)
pts=[((e-ox)*2,(n-oy)*2) for _,e,n,*_ in data]
head(15,279,'01   渠道配置  /  TWD97')
tx(404,279,'全長 200 m     •     中心線沿用現況     •     座標及高程單位 m',2.5,'r')
line(15,271,404,271,L)
for e in range(251300,251500,25):
 x=(e-ox)*2
 tx(x,105,str(e),2.2)
 for n in range(2751790,2751841,10):
  y=(n-oy)*2
  line(x-2,y,x+2,y,L);line(x,y-2,x,y+2,L)
  if e==251300:tx(104,y,str(n),2.1)
insert('NORTH',383,237)
axis=LineString(pts)
def offset(w):return list(axis.offset_curve(w,join_style=2).coords)
for side in [1,-1]:
 path(offset(side*3),E,ls=.55)
 path(offset(side*2.5)+offset(side*2)[::-1],S,True)
path(pts,C)
for i,(x,y) in enumerate(pts):
 line(x,y-5,x,y+5,C,.45)
 tx(x,y-10,sta(i),2.4)
 if i in [0,4,6,7,10]:
  X=[45,134,218,302,358][[0,4,6,7,10].index(i)]
  Y=240 if i!=10 else 211
  path([(x,y+6),(X,Y-4),(X+26,Y-4)])
  tx(X,Y+2,{0:'起點  EL. 12.32',4:'轉折點  PI-01',6:'跌水  0.50 m',7:'轉折點  PI-02',10:'終點  接既有箱涵'}[i],3)
  if i in [4,7]:tx(X,Y+10,f'E {data[i][1]:.3f}   N {data[i][2]:.3f}',2.3)
 if i in [1,4,7]:
  X,Y=pts[i+1];ang=math.atan2(Y-y,X-x)
  line(x+5,y-16,X-4,Y-16,W)
  arrow(X-4,Y-16,math.degrees(ang),W)
  tx((x+X)/2,(y+Y)/2-21,'流向',2.3,l=W,rot=math.degrees(ang))
line(pts[6][0],pts[6][1]-3,pts[6][0],pts[6][1]+3,S)
head(15,94,'02   控制點座標')
box(15,39,218,87)
for j in range(1,6):line(15,39+8*j,218,39+8*j,L)
for x in [52,91,150]:line(x,39,x,87,L)
for j,i in enumerate([-1,0,4,6,7,10]):
 for x,v in zip([33,71,120,184],['位置','樁號','E  (m)','N  (m)'] if j==0 else [['','起點','PI-01','跌水','PI-02','箱涵入口'][j],sta(i),f'{data[i][1]:.3f}',f'{data[i][2]:.3f}']):tx(x,83-j*8,v)
head(234,94,'03   圖例與施工註記')
for j,(l,s) in enumerate([(S,'新設 RC 溝壁'),(C,'渠道中心線'),(E,'現況溝頂概略線'),(W,'下游方向')]):
 x=234+j%2*86;y=83-j//2*10
 line(x,y,x+22,y,l)
 if l==W:arrow(x+22,y,0,W)
 tx(x+27,y,s,2.5,'l')
for j,s in enumerate(['淨寬 2.00，外寬 2.50。現況頂寬暫按 3.00 對稱繪示。','0K+080 右岸低點須複測。跌水及箱涵銜接詳設前須現勘。','左右岸面向下游判定。縱斷面見 C-02，標準斷面見 C-03。']):tx(234,60-9*j,s,2.5,'l')
sheet(2,'縱斷面圖','橫1:500 縱1:100',.5,251292.764,2751550)
depth=[brentq(lambda h:2*h*(h/(1+h))**(2/3)/.015/s**.5-6.5,.1,4) for s in [400,160]]
head(15,279,'01   中心線縱斷面  /  高程 EL. (m)')
tx(404,279,'橫 1:500     縱 1:100     垂直放大 5 倍     /     樁距 20 m',2.5,'r')
line(15,271,404,271,L)
for j,(l,s) in enumerate([(E,'左岸地盤'),('C-RBNK','右岸地盤'),('C-GRND','現況溝底'),(S,'設計牆頂及溝底'),(W,'正常水深水面線')]):
 x=15+j*77
 line(x,261,x+19,261,l);tx(x+23,261,s,2.5,'l')
def Y(h):return 135+(h-10.5)*20
for j in range(10):
 y=135+j*10
 line(21,y,410,y,L)
 tx(15.5,y-(.8 if j==4 else 0),f'{10.5+.5*j:.1f}',2.1)
for i in range(11):line(10+i*40,135,10+i*40,225,L)
for col,l in [(3,E),(4,'C-RBNK'),(5,'C-GRND')]:path([(10+i*40,Y(r[col])) for i,r in enumerate(data)],l)
def bed(i,j):return 11.52-(i-6)*.125 if j else 12.32-i*.05
for j,(a,z) in enumerate([(0,6),(6,10)]):
 for h,l in [(0,S),(1.8,S),(depth[j],W)]:
  line(10+40*a,Y(bed(a,j)+h),10+40*z,Y(bed(z,j)+h),l)
for h in (0,1.8):line(250,Y(12.02+h),250,Y(11.52+h),S)
for x,y,X,s in [(170,Y(12.76),128,'右岸 12.76  待複測'),(250,Y(13.82),259,'0K+120  跌水 0.50 m'),(410,Y(12.82),365,'接箱涵  /  牆頂 EL. 12.82')]:
 path([(x,y),(X,235),(X+24,235)])
 tx(X+12,240,s)
for x,h in [(33,12.32),(211,12.02),(268,11.52),(370,11.02)]:
 X={33:10,211:250,268:250,370:410}[x]
 path([(X,Y(h))]+([(11,142)] if X==10 else [])+[(x,142),(x+21,142)])
 insert('PROFILE_EL',x+10,138.5,{'VALUE':f'EL. {h:.2f}'})
tx(15,127,'設計水位依各段正常水深計算，跌水處不連線。雙值依上游 / 下游排列。',2.4,'l')
tx(405,127,'高程單位 m    /    下游近臨界流，須另核算箱涵回水。',2.4,'r')
box(8,42,412,122)
for j,s in enumerate(['樁號','左岸地盤高','右岸地盤高','現況溝底高','設計溝底高','設計牆頂高','設計水位','坡度']):
 y=117-10*j
 if j:line(8,y+5,412,y+5,L)
 tx(31,y,s,2.1,l='G-HEAD')
line(20,42,20,122,L);line(42,42,42,122,L)
for i,r in enumerate(data):
 x=10+i*40
 if i and i<10:line(x+20,52,x+20,122,L)
 vals=[sta(i)]+[f'{v:.2f}' for v in r[3:]]
 for a in range(3):
  vals.append(' / '.join(f'{bed(i,j)+[0,1.8,depth[j]][a]:.3f}' for j in range(2) if (j==0 and i<=6) or (j==1 and i>=6)))
 for j,s in enumerate(vals):
  tx(14 if i==0 else 405 if i==10 else x,117-10*j,s,2.05 if i in [0,10] else 2.4,l=W if j==6 else T)
line(250,42,250,52,L)
tx(145,47,'1 / 400      L = 120 m');tx(330,47,'1 / 160      L = 80 m')
sheet(3,'標準斷面圖與配筋','1:30',.03,251300,2751500)
head(15,279,'01   RC U 型溝標準斷面  /  面向下游')
tx(404,279,'尺寸及相對高程 m     /     鋼筋直徑、間距及孔徑 mm',2.5,'r')
line(15,271,404,271,L)
ds=d.dimstyles.new('METRE',dxfattribs=dict(dimdsep=46,dimtxt=.07,dimasz=.055,dimexo=.03,dimexe=.04,dimgap=.0225,dimdec=2,dimzin=0,dimtad=1,dimtxsty='JH',dimtih=0,dimtoh=0,dimclrd=256,dimclre=256,dimclrt=256))
def dim(a,z,q,vert=False):
 base=(q,a[1]) if vert else (a[0],q)
 dm=m.add_linear_dim(base=p(*base),p1=p(*a),p2=p(*z),angle=90 if vert else 0,dimstyle='METRE',dxfattribs={'layer':G})
 if not vert and abs(z[0]-a[0])<4:
  dm.set_location(p(157 if q==144 and a[0]<210 else 263,q+2.4),leader=False,relative=False)
 if vert and q==290:dm.set_location(p(294,147),leader=False,relative=False)
 dm.render()
def fill(poly,layer,deg=45,scale=1):
 path(poly,layer,True)
 h=m.add_hatch(dxfattribs={'layer':H})
 h.set_pattern_fill('ANSI31',scale=scale*u,angle=deg-45)
 h.dxf.discard('color')
 h.paths.add_polyline_path([p(*pt) for pt in poly],is_closed=True)
def lead(pt,x,y,s):
 side=1 if x<pt[0] else -1
 path([pt,(x+side*40,y),(x,y)])
 tx(x,y+4,s,2.5,'l' if side==1 else 'r')
def X(v):return 210+v/u
def Z(v):return 164+v/u
line(143,224,X(-1.25),224,G)
for side in (-1,1):
 f=lambda a:X(side*a)
 fill([(f(1.25),218),(f(2.75),218),(f(1.7),Z(-.4)),(f(1.35),Z(-.4)),(f(1.35),154),(f(1.25),154)],E,45*side,2.6)
 line(f(2.75),218,f(3.3),218,E)
 for v in (1.059,1.191):
  path([(f(v),Z(1.74)),(f(v),Z(-.06 if v<1.1 else -.24)),(210,Z(-.06 if v<1.1 else -.24))],R)
  for i in range(9):circle(f(v+(.012 if v<1.1 else -.012)),Z(.09+.2*i),.167,R)
 for h in [.4625,.5375]:line(f(1),Z(h),f(1.25),Z(h),'C-PC')
 line(f(.94),Z(.5),f(1.31),Z(.5),C,.35)
for i in range(12):
 for v in [-.072,-.228]:circle(X(-1.1+.2*i),Z(v),.167,R)
path([(X(a),Z(z)) for a,z in [(-1.25,1.8),(-1,1.8),(-1,0),(1,0),(1,1.8),(1.25,1.8),(1.25,-.3),(-1.25,-.3)]],S,True)
fill([(165,154),(255,154),(255,Z(-.4)),(165,Z(-.4))],'C-PC',45,.61)
for a,z in [(-1.25,-1),(-1,1),(1,1.25)]:dim((X(a),224),(X(z),224),238)
dim((X(-1.25),224),(X(1.25),224),252)
dim((165,Z(-.4)),(255,Z(-.4)),136)
dim((X(1),164),(X(1.25),224),230,True)
dim((X(1.25),154),(X(1.25),164),275,True)
dim((255,Z(-.4)),(255,154),290,True)
dim((X(-1),164),(X(-1.25),Z(.5)),185,True)
dim((X(-1.25),154),(165,154),144)
dim((X(1.25),154),(255,154),144)
insert('LEVEL',194,164,{'EL':'±0.00'})
insert('LEVEL',143,224,{'EL':'+1.80'})
lead((X(-1.191),208),38,237,'牆主筋  D13@200  內外雙層')
lead((X(-1.071),Z(1.09)),38,200,'牆水平筋  D10@200  雙面')
lead((X(-1.125),Z(.5)),38,177,'D75 洩水孔  兩岸各 @2.00 m')
lead((X(-.65),Z(-.24)),38,146,'底版主筋  D13@200  上下雙層')
path([(X(.7),Z(-.072)),(259,172),(391,172)])
tx(391,176,'底版縱向分布筋  D10@200  雙層',2.5,'r')
path([(240,152),(246,140),(297,137),(391,137)])
tx(391,141,'PC  140 kgf/cm²  兩側各外伸 0.10 m',2.5,'r')
lead((X(2.55),204),391,230,'開挖線示意  /  坡率待核')
lead((X(1.65),195),391,192,'分層夯實回填')
line(15,124,404,124,L)
head(15,116,'02   牆面展開示意  /  沿溝底線展開')
# 4 m module, station 18 to 22
x0=36;x1=x0+4/u
box(x0,42,x1,102,S)
line(x0+2/u,42,x0+2/u,77,E)
line(x0+2/u,84,x0+2/u,102,E)
for v in [1,3]:
 x=x0+v/u
 circle(x,42+.5/u,.0375/u,'C-PC')
 line(x-4,42+.5/u,x+4,42+.5/u,C,.4)
 line(x,38,x,42+.5/u+4,C,.4)
dim((x0+1/u,42+.5/u),(x0+3/u,42+.5/u),78)
dim((x0,42),(x0,42+.5/u),24,True)
tx(x0+2/u+4,95,'伸縮縫 @20 m',2.5,'l')
tx(45,49,'D75')
tx(157,49,'D75')
head(202,116,'03   材料與構造註記')
for j,(s,t) in enumerate([
('結構材料','RC  抗壓強度 210 kgf/cm²     /     鋼筋 fy = 4200 kgf/cm²'),
('配筋','淨保護層 0.05 m。轉角彎折、搭接及錨定長度待結構設計。'),
('伸縮縫','兩側牆身每 20 m 設一道，跌水位置另作接縫詳設。'),
('洩水孔','孔中心距當地溝底 0.50 m。首孔暫設於 0K+001，避開伸縮縫。'),
('施工','底版與牆外緣齊平。孔周補強、反濾及開挖支撐須另行核定。'),
('適用範圍','一般直線段。跌水、轉折及箱涵銜接不適用本標準斷面。')]):
 y=103-j*11
 line(202,y-5,404,y-5,L)
 tx(203,y,s,2.5,'l','G-HEAD');tx(239,y,t,2.5,'l')
d.set_modelspace_vport(height=350,center=(251398,2751660))
d.layouts.set_active_layout('C-01 平面圖')
for block in d.blocks:
 for entity in block:
  if entity.dxf.layer=='0' and entity.dxftype() in ('LINE','SOLID'):entity.dxf.layer=G
  if entity.dxftype()=='VIEWPORT':entity.dxf.layer=V
d.saveas('output.dxf')
audit=ezdxf.readfile('output.dxf').audit()
print(len(audit.errors),len(audit.fixes))
