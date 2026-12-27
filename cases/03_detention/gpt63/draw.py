import ezdxf, numpy as np, math
from ezdxf.enums import TextEntityAlignment as TA
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import Delaunay
from scipy.optimize import brentq
from shapely.geometry import LineString,Polygon,box
import matplotlib
matplotlib.use('Agg')
import matplotlib.tri as tri
import matplotlib.pyplot as plt
d=ezdxf.new('R2018',units=6);m=d.modelspace()
d.header['$MEASUREMENT']=1
for st in d.styles:st.dxf.font='msjh.ttc'
for name,seq in [('CHAIN',[2,.95,-.25,.15,-.25,.15,-.25]),('AXIS',[2,1.3,-.25,.2,-.25]),('DASH',[.65,.45,-.2])]:
 d.linetypes.add(name,pattern=seq)
S='C-STRC';T='G-TEXT';W='C-WATR';H='G-HATC';D='G-DIMS';F='G-FRAM';C='C-CNTR';E='C-EXST';R='C-RAIL';L='C-SLOP';U='C-DRAIN';B='C-BNDY';M='C-TOPO-MAJR';I='C-TOPO';V='G-VPRT';K='G-RULE';A='C-FLOW'
for n,w,c,lt in [(S,50,7,''),(T,18,7,''),(W,18,154,'DASH'),(H,9,8,''),(D,18,7,''),(F,50,7,''),(C,13,166,'AXIS'),(E,18,8,'DASH'),(R,25,34,''),(L,18,94,''),(U,30,156,''),(B,50,24,'CHAIN'),(M,30,8,''),(I,13,9,''),(V,9,9,''),(K,18,156,''),(A,25,154,'')]:
 d.layers.add(n,color=c,lineweight=w,linetype=lt or 'Continuous',plot=n!=V)
def at(l):return dict(layer=l)
def pl(p,l=S,q=m,close=False):return q.add_lwpolyline(p,close=close,dxfattribs=at(l))
def line(a,b,l=T,q=m):return q.add_line(a,b,dxfattribs=at(l))
def rect(x,y,X,Y,l=S,q=m):return pl([(x,y),(X,y),(X,Y),(x,Y)],l,q,True)
def txt(x,y,t,h=.25,q=m,l=T,rot=0,left=False):
 return q.add_text(t,height=h,rotation=rot,dxfattribs=at(l)).set_placement((x,y),align=TA.MIDDLE_LEFT if left else TA.MIDDLE_CENTER)
def circle(x,y,r,l=S,q=m):q.add_circle((x,y),r,dxfattribs=at(l))
def fill(p,l=H,q=m,solid=False):
 h=q.add_hatch(color=256,dxfattribs=at(l))
 if not solid:h.set_pattern_fill('ANSI31',scale=.045,color=256)
 h.paths.add_polyline_path(p,is_closed=True)
def concrete(p):pl(p,S,m,True);fill(p)
def slab(x,y,X,Y):concrete([(x,y),(X,y),(X,Y),(x,Y)])
def arrow(a,b,s=.35,l=A,q=m):
 a,b=map(np.array,(a,b));v=b-a;v=s*v/np.linalg.norm(v);u=np.array([-v[1],v[0]])*.37
 line(a,b,l,q);fill([b,b-v+u,b-v-u],l,q,True)
def lead(p,t,h=.25):
 pl(p,T);txt(*((np.array(p[-1])+p[-2])/2+[0,h*.9]),t,h)
def att(b,tag,x,y,h):
 b.add_attdef(tag,(x,y),height=h,dxfattribs=at(T)).set_placement((x,y),align=TA.MIDDLE_CENTER)
def ins(q,n,x,y,vals={},s=1,l=T):
 r=q.add_blockref(n,(x,y),dxfattribs=dict(layer=l,xscale=s,yscale=s,zscale=s))
 if vals:r.add_auto_attribs(vals)
 return r
b=d.blocks.new('LEVEL');pl([(-.14,.23),(0,0),(.14,.23),(-.14,.23),(1.98,.23)],T,b);att(b,'EL',.95,.48,.25)
def el(x,y,z):ins(m,'LEVEL',x,y,{'EL':f'{z:.2f}'})
for nm,rise in [('TOPLEVEL',1.35),('FLOORLEVEL',.75)]:
 b=d.blocks.new(nm)
 pl([(-.14,.23),(0,0),(.14,.23)],T,b,True)
 pl([(0,.23),(0,rise),(1.86,rise)],T,b);att(b,'EL',.95,rise+.24,.24)
b=d.blocks.new('NORTH');circle(0,0,5,K,b);pl([(-2,-4),(0,7),(2,-4),(0,-2)],T,b,True);fill([(0,-2),(0,7),(-2,-4)],T,b,True);txt(0,10,'N',3,b)
for letter in 'AB':
 b=d.blocks.new('CUT_'+letter);circle(0,0,.41,C,b);att(b,'MARK',0,0,.32)
def mark(x,y,a):ins(m,'CUT_'+a,x,y,{'MARK':a},l=C)
for scale in [1,2]:
 d.dimstyles.new('CIVIL'+str(scale),dxfattribs=dict(dimtxt=.25*scale,dimasz=.17*scale,dimexo=.09*scale,dimexe=.13*scale,dimgap=.07*scale,dimtad=1,dimdec=2,dimzin=0,dimdsep=46,dimtxsty='Standard',dimclrd=256,dimclre=256,dimclrt=256,dimtih=0,dimtoh=0,dimlfac=1,dimscale=1))
def dim(a,b,pos,v=False,s=1):
 t=m.add_linear_dim(base=(pos,a[1]) if v else (a[0],pos),p1=a,p2=b,angle=90 if v else 0,dimstyle='CIVIL'+str(s),dxfattribs=at(D))
 if not v and abs(b[0]-a[0])<.49:
  t.set_location((a[0]-.81,pos+.24),leader=False,relative=False)
 if v and 219<pos<222 and abs(b[1]-a[1])<.45:
  t.set_location((pos-.25,a[1]-.76),leader=False,relative=False)
 t.render()
def chain(xs,y,pos,v=False):
 for a,b in zip(xs,xs[1:]):dim((y,a) if v else (a,y),(y,b) if v else (b,y),pos,v)
titles=['排水與水土保持設施配置平面圖','滯洪沉砂池平面圖','A-A、B-B 剖面圖']
b=d.blocks.new('SHEET')
for y in (19,32,45,58,84):line((0,y),(91,y),K,b)
for y,Y,x in [(19,32,45),(32,45,45),(45,58,36),(45,58,65)]:line((x,y),(x,Y),K,b)
for x,y,t in [(9,25,'設計'),(54,25,'審核'),(8,38,'日期'),(54,38,'版次'),(7,51,'圖號'),(43,51,'比例'),(72,51,'單位')]:txt(x,y,t,2.5,b,K)
for tag,x,y,h in [('TITLE',45.5,71,5),('ID',24,51,4),('SCALE',56,51,3),('UNIT',83,51,3),('DATE',28,38,2.5),('REV',73,38,3),('DESIGN',28,25,3),('CHECK',73,25,3)]:att(b,tag,x,y,h)
txt(45.5,9,'初稿，未經技師或建築師審核',3,b,B)
def sheet(i,center):
 id=f'D-0{i}';title=titles[i-1];name=id+' '+title
 if i==1:d.layouts.rename('Layout1',name);q=d.layout(name)
 else:q=d.layouts.new(name)
 q.page_setup(size=(420,297),margins=(0,0,0,0),units='mm')
 rect(4,3,416,294,F,q);line((325,3),(325,294),F,q)
 sc=200 if i==1 else 100
 vp=q.add_viewport(center=(164.5,148.5),size=(320,290),view_center_point=center,view_height=290*sc/1000,dxfattribs=at(V));vp.dxf.flags|=16384
 stamp=ins(q,'SHEET',325,3,dict(TITLE=title,ID=id,SCALE=f'1:{sc}',UNIT='m',DATE='2026.12.27',REV='A',DESIGN='',CHECK=''),l=F)
 if i==1:stamp.get_attrib('TITLE').dxf.width=.79
 line((325,87),(416,87),F,q)
 txt(370.5,284,'山坡地小型開發工程',4,q)
 txt(370.5,275,'水土保持  /  滯洪沉砂與排水',2.5,q,K)
 line((330,269),(411,269),K,q)
 if i!=3:ins(q,'NORTH',403,250)
 for j in range(4):
  x=332+10*j;rect(x,94,x+10,96,K,q)
  if j%2==0:fill([(x,94),(x+10,94),(x+10,96),(x,96)],K,q,True)
 for j in (0,1,2,4):txt(332+10*j,100,str(j*sc//100),2.5,q)
 txt(380,100,'m',2.5,q)
 return q
def group(y,title,*rows):
 txt(331,y,title,3.2,q,K,left=True)
 for i,t in enumerate(rows):txt(331,y-8*(i+1),t,2.5,q,left=True)
q=sheet(1,(30.5,29.5))
group(260,'01   圖例')
for j,(l,t) in enumerate([(B,'基地界線'),(M,'計曲線  2.50 m'),(I,'間曲線  0.50 m'),(L,'挖填坡面（長端起於高側）'),(U,'新設排水溝'),(W,'排水方向'),(E,'既有野溪（概位）'),(S,'鋼筋混凝土池體')]):
 y=250-8*j;line((331,y),(348,y),l,q).dxf.ltscale=5
 if l==W:arrow((345,y),(348,y),2,A,q)
 txt(352,y,t,2.5,q,left=True)
group(181,'02   排水路線','北側溝心距挖方坡頂 1.00，中央分流。','截水及兩側溝淨寬、深各 0.40，壁厚 0.12。','西支入西牆，東支轉入北牆，底標高 102.50。','東牆孔堰經集流槽接淨寬 0.60 放流溝。')
group(138,'03   放樣基準','假設座標，北向為 +Y，高程及尺寸均為 m。','平台西南 (14,22)，東北 (46,42)。','原地形依測點三角網內插，坡界依交點繪製。','池體定位及剖面詳 D-02、D-03。')
data=np.loadtxt('topo.csv',delimiter=',',skiprows=1);xy=data[:,:2];z=data[:,2];tin=Delaunay(xy);f=LinearNDInterpolator(tin,z)
bd=np.loadtxt('boundary.csv',delimiter=',',skiprows=1);pl(bd,B,m,True)
# sample outward normals, including radial corner fans
edge=[];day=[]
def ray(x,y,angle):
 a=np.array([x,y]);v=np.array([math.cos(angle),math.sin(angle)])
 cut=f(x,y)>106
 r=brentq(lambda r:float(f(*(a+r*v)))-106+(-r if cut else r/1.5),0,9)
 edge.append(a);day.append(a+r*v)
for x in np.linspace(14,46,129):ray(x,42,np.pi/2)
north=LineString(day).offset_curve(1)
for a in np.linspace(90,0,31)[1:]:ray(46,42,np.deg2rad(a))
for y in np.linspace(42,22,81)[1:]:ray(46,y,0)
for a in np.linspace(0,-90,31)[1:]:ray(46,22,np.deg2rad(a))
for x in np.linspace(46,14,129)[1:]:ray(x,22,-np.pi/2)
for a in np.linspace(-90,-180,31)[1:]:ray(14,22,np.deg2rad(a))
for y in np.linspace(22,42,81)[1:]:ray(14,y,np.pi)
for a in np.linspace(180,90,31)[1:-1]:ray(14,42,np.deg2rad(a))
print('toe',min(y for x,y in day),'north',north.bounds)
pl(day,L,m,True);rect(14,22,46,42)
dist=0;j=0
for i,(a,b) in enumerate(zip(edge,day)):
 dist+=max(np.linalg.norm(a-edge[i-1]),np.linalg.norm(b-day[i-1]))
 if dist<.98 or np.linalg.norm(b-a)<.23:continue
 dist=0;j+=1
 if f(*a)>106:a,b=b,a
 line(a,a+(b-a)*(.92 if j%2 else .46),L)
txt(30,35,'整地平台',1,m);txt(30,32.8,'EL. 106.00',.8)
txt(30,39.8,'北側挖方坡  1 : 1.0',.62);txt(30,24.8,'南側填方坡  1 : 1.5',.62)
dim((14,22),(46,22),27.5,s=2);dim((14,22),(14,42),18,True,2)
nc=list(north.coords);mid=north.interpolate(.5,normalized=True)
def channel(p,width=.4,wall=.12):
 a=LineString(p)
 for sign in (-1,1):
  o=list(a.offset_curve(sign*(width/2+wall),join_style=2).coords)
  k=list(a.offset_curve(sign*width/2,join_style=2).coords)
  pl(o+k[::-1],U,m,True)
 pl(p,W)
channel([(29.7,11.8),(9,11.8),(9,nc[0][1])]+nc+[(51,nc[-1][1]),(51,16.5),(43,16.5),(43,14.3)])
for a,b1 in [((9,38),(9,35)),((9,21),(9,18)),((51,38),(51,35)),((51,24),(51,21)),((17,11.8),(20,11.8)),((49,16.5),(46,16.5)),((43,16.3),(43,15)),((51,10),(54,10))]:arrow(a,b1,.72)
for r,s in [(.41,.31),(.59,.69)]:arrow(north.interpolate(r,normalized=True).coords[0],north.interpolate(s,normalized=True).coords[0],.75)
circle(mid.x,mid.y,.35,A)
def pond(x,detail=False):
 rect(x+29.4,5.4,x+45.6,14.6,E)
 for pts in [[(29.7,11.6),(29.7,5.7),(45.3,5.7),(45.3,8.5),(45,8.5),(45,6),(30,6),(30,11.6)],[(29.7,12),(29.7,14.3),(42.8,14.3),(42.8,14),(30,14),(30,12)],[(43.2,14),(45,14),(45,11.5),(45.3,11.5),(45.3,14.3),(43.2,14.3)]]:
  p=[(x+a,b) for a,b in pts];pl(p,S,m,True)
  if detail:fill(p)
 rect(x+30,6,x+31,7)
 for sign in [-1,1]:
  pl([(x+a,10+sign*b) for a,b in [(45.3,1.5),(46,1.5),(48,.3),(48,.45),(46,1.65),(45.3,1.65)]],U,m,True)
 channel([(x+48,10),(x+(49.5 if detail else 60),10)],.6,.15)
 for u in (45,45.3):line((x+u,8.5),(x+u,11.5),K)
 for y in (9.85,10.15):line((x+45,y),(x+45.3,y),E)
pond(0);txt(37.5,10,'滯洪沉砂池',.73);txt(37.5,8.2,'池頂 103.00',.52)
for x in (59,61):line((x,4),(x,16),E)
txt(54.6,18.6,'既有野溪',.56);txt(54,7.9,'放流口 EL. 99.00',.53)
txt(19,13.3,'西支排水溝',.56);txt(53,31,'東支排水溝',.56,rot=90)
txt(30,49,'截水溝分水點',.6);line((30,48.4),(mid.x,mid.y+.35))
# contour labels in actual breaks
cs=plt.tricontour(tri.Triangulation(*xy.T,tin.simplices),z,levels=np.arange(98,115,.5))
mask=box(14,22,46,42).union(box(29.4,5.4,45.6,14.6))
for bounds in [(25,48,35,50),(14,12.55,24,14),(52.35,27,53.6,35),(49,7,59,8.7),(52,17.6,57,19.6),(58.8,4,61.5,16)]:mask=mask.union(box(*bounds))
for level,parts in zip(cs.levels,cs.allsegs):
 l=M if level%2.5==0 else I
 for part in parts:
  if len(part)<2:continue
  g=LineString(part).intersection(Polygon(bd)).difference(mask)
  p=g.intersection(LineString([(6.9,2),(6.9,58)]))
  if p.geom_type=='Point' and not p.is_empty and 3<p.y<56.8:
   txt(6.9,p.y,f'{level:.1f}',.5,m,T);g=g.difference(box(5.8,p.y-.6,8,p.y+.6))
  elif level<=100.5 and g.length>4:
   seg=max(getattr(g,'geoms',[g]),key=lambda c:c.length)
   p=seg.interpolate(.5,normalized=True)
   if p.y>1.83 and seg.length>3:
    txt(p.x,p.y,f'{level:.1f}',.5);g=g.difference(box(p.x-1.1,p.y-.5,p.x+1.1,p.y+.5))
  for seg in getattr(g,'geoms',[g]):
   if seg.length>.05:pl(seg.coords,l)
plt.close()
q=sheet(2,(137.5,10))
group(260,'01   定位與水位','內牆西南角 (30, 6)','內牆東北角 (45, 14)','池底 100.00，沉砂面 100.50。','滯洪滿水位 102.30，池頂 103.00。','欄杆高 1.10，頂標高 104.10。')
group(208,'02   開口中心座標','西牆 (30, 11.80)，北牆 (43, 14)。','兩入口淨寬 0.40，溝底 102.50。','東牆 (45, 10)，孔底 100.50。','溢洪口與孔口同軸，堰頂 102.30。','集流槽由 3.00 收至 0.60，詳 D-03。')
group(157,'03   構造索引','虛線外框為底版，點鏈線為剖切線。','欄杆沿牆心，開口上方跨越，梯口設門。','集水坑緊貼西南角，坑底 99.50。','北牆內側爬梯中心 X = 33.00。','尺寸採內淨距，牆及版另標。')
pond(100,True)
channel([(128.3,11.8),(129.7,11.8)]);channel([(143,16.5),(143,14.3)])
for a,b1 in [((128.35,11.8),(129.5,11.8)),((143,16.35),(143,14.6)),((148.15,10),(149.4,10))]:arrow(a,b1)
rect(129.85,5.85,145.15,14.15,R)
for x in np.linspace(129.85,145.15,11):
 for y in [5.85,14.15]:circle(x,y,.065,R)
for x in (129.85,145.15):
 for y in [7.25,8.4,11.6,12.8]:circle(x,y,.065,R)
rect(132.7,13.62,133.3,14,R)
for y in (13.75,13.87):line((132.7,y),(133.3,y),R)
for a,b1 in [(122.66,123.04),(123.8,124.35),(125.2,145.8),(146.7,150.2),(151.1,152)]:line((a,10),(b1,10),C)
for a,b1 in [(.5,7.35),(8,19.3)]:line((130.5,a),(130.5,b1),C)
for x in [122.25,152.2]:
 mark(x,10,'A');arrow((x+.52,10),(x+.52,11),.27,C)
for y in (.18,19.55):
 mark(130.5,y,'B');arrow((130.5,y-.48),(129.5,y-.48),.27,C)
chain([130,145],5.7,3.3);chain([129.7,145.3],5.7,2.3);chain([129.4,145.6],5.4,1.3)
chain([130,133,142.8,143.2,145],14.3,18.3)
chain([6,11.6,12,14],129.7,127.25,True)
chain([6,14],129.7,124.95,True);chain([5.4,14.6],129.4,123.55,True)
chain([6,8.5,11.5,14],145.3,146.5,True)
chain([9.7,10.3],149.5,150.9,True)
chain([130,131],7,7.8);chain([6,7],131,131.97,True)
txt(137.7,11.9,'滯洪沉砂池',.51);el(136.7,10.55,100)
lead([(130.85,6.91),(132.45,8.55),(135.65,8.55)],'集水坑 深 0.50')
lead([(133,13.7),(134.6,15.8),(138,15.8)],'不鏽鋼爬梯')
lead([(141,5.85),(142,4.42),(145,4.42)],'池邊欄杆')
lead([(145.15,10.15),(148,13),(151.5,13)],'孔口 Ø0.30')
lead([(145.12,8.55),(148,6.5),(151.5,6.5)],'溢洪口')
txt(148.95,9,'放流溝');txt(128.55,12.75,'西入池口');txt(144.55,16,'北入池口')
txt(137.5,22.1,'滯洪沉砂池平面圖',.5);txt(137.5,20.95,'D-02   /   1 : 100',.28,m,K)
txt(137.5,-1,'A-A 向北看     /     B-B 向西看     /     剖面詳 D-03',.3)
q=sheet(3,(210,94.5))
group(260,'01   剖面基準','A-A 沿 Y = 10.00，B-B 沿 X = 30.50。','各剖面縱橫同尺度，高程採絕對標高。','藍虛線為水位，灰虛線為原地盤。','斜線為 RC，底版下設 PC 墊層。')
group(216,'02   孔堰及附屬設施','孔徑 0.30，孔心 100.65，孔底 100.50。','東牆堰頂與滯洪滿水位齊平。','集流槽底暫取 100.30，順降接野溪。','西、北入口及爬梯以後方投影表示。','集水坑底版下折，維持版厚 0.40。')
group(164,'03   容量檢核  /  待確認','沉砂  15 × 8 × 0.50 = 60 m³，需求 55 m³。','滯洪  15 × 8 × 1.80 = 216 m³。','需求 230 m³，尚缺 14 m³，須修正設計。','孔口出流及下游通洪能力須另行檢核。','本圖未含結構配筋及基礎設計。')
def fence(x,X,y,n):
 for h in [.55,1.1]:line((x,y+h),(X,y+h),R)
 for u in np.linspace(x,X,n+1):rect(u-.025,y,u+.025,y+1.1,R)
def ground(x,y,a,b1,ns=False):
 pp=np.linspace(a,b1,32);pl([(x+p,y+float(f(30.5,p+6) if ns else f(30+p,10))-100) for p in pp],E)
def section(x,y,n):
 ns=n==8;X=x+n
 if ns:
  concrete([(x-.6,y-.9),(x+1.3,y-.9),(x+1.3,y-.4),(X+.6,y-.4),(X+.6,y),(x+1,y),(x+1,y-.5),(x-.6,y-.5)])
  pl([(x-.6,y-.9),(x+1.3,y-.9),(x+1.3,y-.4),(X+.6,y-.4),(X+.6,y-.5),(x+1.4,y-.5),(x+1.4,y-1),(x-.6,y-1)],S,m,True)
 else:
  slab(x-.6,y-.4,X+.6,y);rect(x-.6,y-.5,X+.6,y-.4)
 slab(x-.3,y-.5*ns,x,y+3)
 if ns:slab(X,y,X+.3,y+3)
 else:
  slab(X,y,X+.3,y+.5);slab(X,y+.8,X+.3,y+2.3)
  pl([(X+.3,y+.3),(X+2.7,y+.27),(X+4.6,y+.07),(X+4.6,y-.08),(X+2.7,y+.12),(X+.3,y+.15)],U,m,True)
  arrow((X+.4,y+.66),(X+2,y+.66))
  lead([(X+.18,y+.77),(X+1.8,y+1.7),(X+4.8,y+1.7)],'放流孔 Ø0.30')
  lead([(X+.15,y+2.3),(X+1.6,y+3.1),(X+4.8,y+3.1)],'堰頂 102.30')
  for u in [x+2.7,x+3.3]:line((u,y),(u,y+4.1),R)
  for h in np.arange(.25,4,.3):line((x+2.7,y+h),(x+3.3,y+h),R)
  lead([(x+3,y+3.5),(x+4,y+4.85),(x+6,y+4.85)],'爬梯')
 k=X-(2.2)
 pl([(x,y+3),(k,y+3),(k,y+2.5),(k+.4,y+2.5),(k+.4,y+3),(X,y+3)],K)
 lead([(k+.2,y+2.55),(k-.6,y+4.85),(k-3.3,y+4.85)],'西入池口' if ns else '北入池口')
 fence(x-.15,X+.15,y+3,5 if ns else 10)
 for h,t in [(.5,'沉砂面 100.50'),(2.3,'滿水位 102.30')]:
  line((x,y+h),(X,y+h),W);txt(x+n*.55,y+h+.24,t,.23,m,A)
 ins(m,'TOPLEVEL',x+.4,y+3,{'EL':'103.00'})
 ins(m,'FLOORLEVEL',x+1.5 if ns else x+4,y,{'EL':'100.00'})
 ground(x,y,-3.6,-.3,ns)
 if ns:ground(x,y,n+.3,n+2.8,ns)
 else:ground(x,y,n+.3,n+5,ns)
 chain([y,y+.5,y+2.3,y+3,y+4.1],x-.3,x-1.3,True)
 chain([y,y+3],x-.3,x-2.55,True)
 chain([x,X],y-.4,y-2.15);chain([x-.6,X+.6],y-.5,y-3.05 if ns else y-3.65)
 if ns:
  chain([x,x+1],y-.5,y-1.76)
  lead([(x+.55,y-.5),(x+2.4,y-1.39),(x+5.5,y-1.39)],'坑底 99.50')
  chain([y-.5,y],x,X+1.65,True)
 else:
  dim((x-.6,y-.4),(x-.3,y-.4),y-1.35)
  dim((x-.3,y),(x,y),y-2.78)
  chain([y-.4,y],X+.6,X+3.9,True)
  chain([y-.5,y-.4],X+.6,X+5.35,True)
  lead([(X-4,y-.45),(X-3,y-1.35),(X,y-1.35)],'PC 厚 0.10')
  lead([(x-3.5,y+1.95),(x-4.2,y+2.5),(x-5.9,y+2.5)],'原地盤',.23)
 txt(x+n/2,y+6.5,('B-B   南北向剖面' if ns else 'A-A   東西向剖面'),.5)
section(201,100,15);section(198,86,8)
x=214;y=86
pl([(x,y),(x+8,y),(x+8,y+3),(x+5.5,y+3),(x+5.5,y+2.3),(x+2.5,y+2.3),(x+2.5,y+3),(x,y+3)],S,m,True)
slab(x-.3,y-.4,x+8.3,y);rect(x-.3,y-.5,x+8.3,y-.4)
circle(x+4,y+.65,.15);line((x+4,y-.2),(x+4,y+2.2),C)
fence(x,x+8,y+3,1)
for dx in [2.5,5.5]:line((x+dx,y+3),(x+dx,y+4.1),R)
chain([x+2.5,x+5.5],y+3,y+5)
chain([y,y+.5,y+2.3,y+3],x+8,x+9.25,True)
chain([x,x+4,x+8],y,y-2.15)
lead([(x+4,y+.65),(x+5.2,y+1.5),(x+7.8,y+1.5)],'Ø0.30')
el(x+2.8,y+2.3,102.3)
txt(x+4,y+6.5,'東牆立面（由池內看）',.45)
line((195,95.2),(225,95.2),K)
txt(210,81.3,'剖面與立面   /   1 : 100     單位 m',.3,m,K)
d.set_modelspace_vport(70,center=(30,30))
d.header['$PSLTSCALE']=0
for ent in d.query('*[layer=="0"]'):
 ent.dxf.layer=D
 ent.dxf.color=256
for vp in d.query("VIEWPORT"):vp.dxf.layer=V
d.saveas('output.dxf')
a=ezdxf.readfile('output.dxf').audit();print('audit',len(a.errors),len(a.fixes))
