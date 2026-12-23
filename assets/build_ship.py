# Builds the twin-barrel hauler in its own Blender scene. Re-runnable.
import bpy, bmesh, math, random
import numpy as np
from mathutils import Vector, Matrix
random.seed(7); rng=np.random.default_rng(7)
SC="Spaceship"
# ---------- scene (own scene, leaves the original one alone)
if SC in bpy.data.scenes:
    sc=bpy.data.scenes[SC]
    for o in list(sc.collection.all_objects): bpy.data.objects.remove(o,do_unlink=True)
    for c in list(sc.collection.children): bpy.data.collections.remove(c)
else: sc=bpy.data.scenes.new(SC)
bpy.context.window.scene=sc
for blk in (bpy.data.meshes,bpy.data.materials,bpy.data.images,bpy.data.worlds,bpy.data.lights,bpy.data.cameras):
    for b in list(blk):
        if b.name.startswith("SS_"): blk.remove(b)
def coll(n):
    c=bpy.data.collections.new(n); sc.collection.children.link(c); return c
C_BAR,C_POD,C_CRAFT,C_ENV=[coll(n) for n in("Barrels","Engine pods","Cockpit craft","Camera and lights")]
# ---------- layout: the ship is mirrored about the plane y = YC, nose towards +X, up +Z
SPACING=10.8; YC=-3-SPACING/2
# camera least-squares fitted to the painting for this symmetric ship (camera -> world)
R=Matrix(((-.57315,.19845,.79506),(.81937,.12498,.55948),(.01166,.97211,-.23423))).to_quaternion().to_matrix()
CAM=Vector((14.1715,7.6917,-7.0836)); F=1131.5
def mirror(objs):
    """true mirror copies across the centre plane"""
    M=Matrix.Translation((0,2*YC,0))@Matrix.Diagonal((1,-1,1,1))
    for o in list(objs):
        me=o.data.copy(); me.name=o.data.name+"_mir"; me.transform(M); me.flip_normals()
        n=bpy.data.objects.new(o.name.replace("near","far") if "near" in o.name else o.name+" R",me); o.users_collection[0].objects.link(n)
# ---------- mesh helpers
def mesh(name,verts,faces,mat,col,uvs=None,smooth=True,midx=None,sharp=35):
    me=bpy.data.meshes.new("SS_"+name); me.from_pydata([tuple(v) for v in verts],[],faces)
    for m in (mat if isinstance(mat,list) else [mat]): me.materials.append(m)
    if uvs:
        l=me.uv_layers.new(name="UVMap")
        for p in me.polygons:
            for k,li in enumerate(p.loop_indices): l.data[li].uv=uvs[p.index][k]
    if midx:
        for p,i in zip(me.polygons,midx): p.material_index=i
    bm=bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm,faces=bm.faces)
    if smooth:
        for f in bm.faces: f.smooth=True
        for e in bm.edges:
            if len(e.link_faces)==2 and e.calc_face_angle(0)>math.radians(sharp): e.smooth=False
    bm.to_mesh(me); bm.free()
    o=bpy.data.objects.new(name,me); col.objects.link(o); return o
def rings(name,rs,mat,col,ulen=None,caps=True,**k):
    n=len(rs[0]); V=[v for r in rs for v in r]; Fs=[];U=[]
    if ulen is None:
        ulen=[0]; c=[sum((Vector(p) for p in r),Vector())/n for r in rs]
        for a,b in zip(c,c[1:]): ulen.append(ulen[-1]+(b-a).length)
    for i in range(len(rs)-1):
        for j in range(n):
            j2=(j+1)%n; Fs.append((i*n+j,i*n+j2,(i+1)*n+j2,(i+1)*n+j))
            U.append(((ulen[i],j/n),(ulen[i],(j+1)/n),(ulen[i+1],(j+1)/n),(ulen[i+1],j/n)))
    if caps:
        for i in (0,len(rs)-1):
            Fs.append(tuple(range(i*n,i*n+n))); U.append(tuple((ulen[i],.5) for _ in range(n)))
    return mesh(name,V,Fs,mat,col,U,**k)
def spow(v,e): return math.copysign(abs(v)**e,v)
def loft(name,secs,mat,col,M=None,n=48,**k):
    """secs: (x, cy, cz, ry, rz, squareness) superellipse sections along local X"""
    M=M or Matrix.Identity(4); rs=[]
    for x,cy,cz,ry,rz,q in secs:
        e=2/q; rs.append([M@Vector((x,cy+ry*spow(math.cos(t),e),cz+rz*spow(math.sin(t),e)))
            for t in (2*math.pi*(i+.5)/n for i in range(n))])
    return rings(name,rs,mat,col,**k)
def smooth_pts(pts,sub):
    p=[Vector(q) for q in pts]; p=[p[0]*2-p[1]]+p+[p[-1]*2-p[-2]]; out=[]
    for i in range(1,len(p)-2):
        for s in range(sub):
            t=s/sub; a,b,c,d=p[i-1:i+3]
            out.append(.5*((2*b)+(c-a)*t+(2*a-5*b+4*c-d)*t*t+(3*b-a-3*c+d)*t**3))
    return out+[p[-2]]
def tube(name,pts,r,mat,col,sub=8,n=16,**k):
    q=smooth_pts(pts,sub) if sub>1 else [Vector(p) for p in pts]
    rad=r if isinstance(r,(list,tuple)) else [r]*len(pts)
    N=None; rs=[]
    for i,p in enumerate(q):
        T=(q[min(i+1,len(q)-1)]-q[max(i-1,0)]).normalized()
        if N is None: N=T.orthogonal().normalized()
        N=(N-T*N.dot(T)).normalized(); B=T.cross(N)
        f=i/(len(q)-1)*(len(rad)-1); a=int(min(f,len(rad)-2)) if len(rad)>1 else 0
        rr=rad[a]+(rad[a+1]-rad[a])*(f-a)
        rs.append([p+(N*math.cos(t)+B*math.sin(t))*rr for t in (2*math.pi*j/n for j in range(n))])
    return rings(name,rs,mat,col,**k)
def boxes(name,items,mat,col):
    V=[];Fs=[]
    for c,ax,ay,az in items:
        b=len(V); V+=[c+ax*i+ay*j+az*k for i in(-1,1) for j in(-1,1) for k in(-1,1)]
        Fs+=[tuple(b+i for i in f) for f in((0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3))]
    return mesh(name,V,Fs,mat,col,smooth=False)
def greeble(ob,count,size,h,mat,col,filt=lambda c,n:True):
    fs=[p for p in ob.data.polygons if p.area>.002 and len(p.vertices)==4]; w=[p.area for p in fs]; it=[]
    for p in random.choices(fs,w,k=count):
        v=[ob.data.vertices[i].co for i in p.vertices]; s,t=random.random(),random.random()
        c=(v[0]*(1-s)+v[1]*s)*(1-t)+(v[3]*(1-s)+v[2]*s)*t; n=p.normal.copy()
        if not filt(c,n): continue
        a=Vector((1,0,0)); a=a-n*a.dot(n)
        if a.length<.3: a=Vector((0,0,1)); a-=n*a.dot(n)
        a.normalize(); b=n.cross(a)
        it.append((c,a*random.uniform(.6,2.2)*size,b*random.uniform(.25,.8)*size,n*random.uniform(.3,1)*h))
    return boxes(ob.name+" greebles",it,mat,col)
# ---------- images
def image(name,arr,data=False):
    h,w=arr.shape[:2]; im=bpy.data.images.new("SS_"+name,w,h,alpha=False)
    if data: im.colorspace_settings.name=[i.identifier for i in bpy.types.ColorManagedInputColorspaceSettings.bl_rna.properties["name"].enum_items if i.identifier=="Non-Color"][0]
    px=np.ones((h,w,4),np.float32); px[...,:3]=np.clip(arr,0,1); im.pixels.foreach_set(px.ravel()); im.update(); im.pack(); return im
def panel_tex(N=2048):
    a=np.zeros((N,N,3),np.float32)        # R lines, G windows, B tone
    def split(x,y,w,h,d):
        if d>0 and max(w,h)>110 and (max(w,h)>420 or random.random()<.86):
            f=random.uniform(.3,.7)
            if w>h*random.uniform(.7,1.4): k=int(w*f); split(x,y,k,h,d-1); split(x+k,y,w-k,h,d-1)
            else: k=int(h*f); split(x,y,w,k,d-1); split(x,y+k,w,h-k,d-1)
            return
        a[y:y+h,x:x+w,2]=random.random(); a[y:y+6,x:x+w,0]=1; a[y:y+h,x:x+6,0]=1
        r=random.random()
        if r<.38 and w>40 and h>40:       # window rows
            st=random.choice((26,32,40)); s=random.choice((10,12,14))
            for yy in range(y+12,y+h-12,st):
                for xx in range(x+12,x+w-12,st):
                    if random.random()<.62: a[yy:yy+s,xx:xx+s+random.choice((0,0,4)),1]=1
        elif r<.5: 
            for xx in range(x+14,x+w-10,18): a[y+14:y+h-14,xx:xx+5,0]=.9
        for _ in range(2):
            if random.random()<.4 and w>20 and h>20:
                xx=random.randint(x+5,x+w-10); yy=random.randint(y+5,y+h-10); a[yy:yy+12,xx:xx+12,1]=1
    split(0,0,N,N,10); return image("panels",a,True)
PAN=panel_tex()
BL=14.6; BW=6.; BH=2.8; cy,cz=.7,.75     # barrel length/width/height, chamfers
OCT=[(-BW/2+cy,BH/2),(BW/2-cy,BH/2),(BW/2,BH/2-cz),(BW/2,-BH/2+cz),(BW/2-cy,-BH/2),(-BW/2+cy,-BH/2),(-BW/2,-BH/2+cz),(-BW/2,BH/2-cz)]
def barrel_tex():
    S=150; W=int(BL*S); B=256; out=np.zeros((8*B,W,3),np.float32)
    X=np.broadcast_to(((np.arange(W)+.5)/S)[None],(B,W))
    wl=lambda *c:np.array(c,np.float32)
    YEL,ORG,RED,CRM,BLU,DRK=wl(.98,.86,.18),wl(.98,.58,.28),wl(.84,.11,.08),wl(.95,.91,.74),wl(.40,.50,.74),wl(.07,.09,.13)
    bands=[(2.75,3.35),(4.5,4.75),(4.95,5.3),(6.9,7.15),(7.35,7.9),(9.3,9.7),(10.3,10.6),(11.2,11.5),(12.1,12.4),(13.0,13.4)]
    dark=[(2.75,3.5),(4.3,4.75),(5.3,6.0),(6.9,7.3),(7.9,8.8),(9.3,9.8),(10.3,10.8),(11.3,11.8),(12.3,12.8),(13.3,13.8)]
    inb=lambda bs:np.any([(X>=a)&(X<b) for a,b in bs],0)
    for f in range(8):
        a,b=OCT[f],OCT[(f+1)%8]; L=math.dist(a,b); T=np.broadcast_to(((np.arange(B)+.5)/B*L)[:,None],(B,W))
        c=np.zeros((B,W,3),np.float32); side=f in(2,6); under=f==4; low=f in(3,5)
        fr=X<2.75
        if under:
            c[:]=wl(.36,.43,.42); c[inb(dark)]=DRK
            d=((X*1.0+T*.0)%1.1)<.5; c[fr]=wl(.40,.10,.10); c[fr&d]=wl(.52,.17,.13); c[fr&(X<.12)]=YEL
        else:
            c[:]=CRM if not low else wl(.80,.82,.62)
            if low: c[inb(dark)]=DRK
            else:
                c[inb(bands)]=BLU
                for lo,hi in((3.6,4.35),(5.4,6.7),(8.0,9.1)):
                    for t0 in np.linspace(.18,.82,3 if side else 5): c[(X>lo)&(X<hi)&(abs(T/L-t0)<.045)&(((X*1.3+t0*5)%1)<.8)]=ORG
                for lo in (9.9,10.8,11.8,12.7): c[(X>lo)&(X<lo+.22)]=wl(.97,.80,.35)
            sgn=1 if side or f in(0,) else -1
            d=((X+sgn*T*(.9 if f else .5))%1.25)<.62
            c[fr]=YEL; c[fr&d]=RED if low or f in(1,7) else ORG
            if side: c[fr&d&(X<1.1)]=wl(.95,.40,.16)
        # paint wear, panel lines, specks
        nz=rng.random((B//8,W//8)); nz=np.kron(nz,np.ones((8,8)))[:B,:W]; g=np.ones((B,W)); g[:nz.shape[0],:nz.shape[1]]=.93+.09*nz
        c*=g[...,None]
        for x0 in np.arange(.45,BL,.46): c[:,int(x0*S):int(x0*S)+2]*=.62
        for t0 in np.arange(.32,L-.1,.33): k=int(t0/L*B); c[k:k+max(2,int(2*B/L/S))]*=.62
        for _ in range(int(40*L)):
            x0,y0=rng.integers(0,W-22),rng.integers(0,B-16); sw=rng.integers(4,16); sh=int(max(3,5/L*2)); c[y0:y0+sh,x0:x0+sw]*=.2
        out[f*B:(f+1)*B]=c
    return image("barrel_livery",out)
def checker_tex(): 
    N=1024; i=np.arange(N)//(N//8); ck=((i[:,None]+i[None])%2)[...,None]
    a=np.where(ck,np.array([.45,.48,.42]),np.array([.36,.04,.06])).astype(np.float32)
    a*=(.88+.12*np.kron(rng.random((64,64)),np.ones((16,16))))[...,None]
    for _ in range(260): x,y=rng.integers(0,N-12,2); a[y:y+3,x:x+rng.integers(3,12)]*=.4
    return image("checker",a)
# ---------- materials
class Mat:
    def __init__(s,name,rough=.45,metal=0.):
        s.m=bpy.data.materials.new("SS_"+name); s.m.use_nodes=True; s.t=s.m.node_tree
        s.b=next(n for n in s.t.nodes if n.type=="BSDF_PRINCIPLED"); s.b.inputs["Roughness"].default_value=rough; s.b.inputs["Metallic"].default_value=metal
    def n(s,k,**p):
        x=s.t.nodes.new(k); [setattr(x,a,v) for a,v in p.items()]; return x
    def l(s,a,b): s.t.links.new(a,b)
    def math(s,op,a,b=None,c=None):
        x=s.n("ShaderNodeMath",operation=op)
        for i,v in enumerate((a,b,c)):
            if v is None: continue
            if isinstance(v,(int,float)): x.inputs[i].default_value=v
            else: s.l(v,x.inputs[i])
        return x.outputs[0]
    def mix(s,f,a,b,mode="MIX"):
        x=s.n("ShaderNodeMix",data_type="RGBA",blend_type=mode)
        fi=next(i for i in x.inputs if i.enabled and i.type=="VALUE"); ci=[i for i in x.inputs if i.enabled and i.type=="RGBA"]
        for sk,v in((fi,f),(ci[0],a),(ci[1],b)):
            if isinstance(v,(int,float)): sk.default_value=v
            elif isinstance(v,tuple): sk.default_value=(*v,1) if len(v)==3 else v
            else: s.l(v,sk)
        return next(o for o in x.outputs if o.enabled and o.type=="RGBA")
    def finish(s,col): s.l(col,s.b.inputs["Base Color"]); return s.m
def lin(h): 
    return tuple((c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4) for c in (int(h[i:i+2],16)/255 for i in(0,2,4)))
def paneled(name,base,shade,line=(.02,.01,.03),win=(.012,.01,.02),scale=.22,stripes=None,rough=.4,lines=.5):
    """stripes: (colour, frequency, duty, 'uv' or direction vector)"""
    m=Mat(name,rough); tc=m.n("ShaderNodeTexCoord"); mp=m.n("ShaderNodeMapping"); mp.inputs["Scale"].default_value=(scale,)*3
    m.l(tc.outputs["Object"],mp.inputs[0]); im=m.n("ShaderNodeTexImage",image=PAN,projection="BOX",projection_blend=.02); m.l(mp.outputs[0],im.inputs[0])
    sp=m.n("ShaderNodeSeparateColor"); m.l(im.outputs[0],sp.inputs[0])
    nz=m.n("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value=.9; nz.inputs["Detail"].default_value=6; m.l(tc.outputs["Object"],nz.inputs["Vector"])
    f=m.math("MULTIPLY_ADD",sp.outputs[2],.45,m.math("MULTIPLY_ADD",nz.outputs[0],1.6,-.62))
    f=m.math("MINIMUM",m.math("MAXIMUM",f,0.),1.); c=m.mix(f,base,shade)
    if stripes:
        sc_,fr,du,dr=stripes
        if dr=="uv":
            s=m.n("ShaderNodeSeparateXYZ"); m.l(tc.outputs["UV"],s.inputs[0]); v=s.outputs[0]
        else:
            d=m.n("ShaderNodeVectorMath",operation="DOT_PRODUCT"); d.inputs[1].default_value=dr; m.l(tc.outputs["Object"],d.inputs[0]); v=d.outputs["Value"]
        c=m.mix(m.math("LESS_THAN",m.math("FRACT",m.math("MULTIPLY",v,fr)),du),c,sc_)
    c=m.mix(m.math("MULTIPLY",sp.outputs[0],lines),c,line); c=m.mix(sp.outputs[1],c,win)
    bp=m.n("ShaderNodeBump"); bp.inputs["Strength"].default_value=.35; bp.inputs["Distance"].default_value=.03
    m.l(m.math("SUBTRACT",m.math("MULTIPLY",sp.outputs[2],.4),m.math("ADD",sp.outputs[0],sp.outputs[1])),bp.inputs["Height"]); m.l(bp.outputs[0],m.b.inputs["Normal"])
    return m.finish(c)
def plain(name,c,rough=.4,metal=0.,emit=0):
    m=Mat(name,rough,metal); m.b.inputs["Base Color"].default_value=(*c,1)
    if emit: m.b.inputs["Emission Color"].default_value=(*c,1); m.b.inputs["Emission Strength"].default_value=emit
    return m.m
def textured(name,im,rough=.5,emit=0):
    m=Mat(name,rough); t=m.n("ShaderNodeTexImage",image=im); m.l(t.outputs[0],m.b.inputs["Base Color"])
    if emit: m.l(t.outputs[0],m.b.inputs["Emission Color"]); m.b.inputs["Emission Strength"].default_value=emit
    return m.m
MAG=paneled("magenta",lin("F7B0EE"),lin("D66FD2"),line=lin("5A1560"))
MAGD=paneled("magenta_deep",lin("DE7ED2"),lin("A03A9C"),line=lin("2A0830"),scale=.3)
RIB=paneled("magenta_rib",lin("F6B4EC"),lin("D67AD2"),line=lin("5A1560"),lines=.35)
YEL=paneled("yellow",lin("EFE05A"),lin("C9B437"),line=lin("4A3F10"),scale=.33)
YSTR=paneled("yellow_black",lin("F2DF4E"),lin("D9C23C"),scale=.33,stripes=((.012,.012,.015),1.7,.45,"uv"))
PSTR=paneled("pink_yellow",lin("D868C8"),lin("B24AB0"),scale=.33,stripes=(lin("F0E070"),2.4,.4,"uv"))
OSTR=paneled("orange_white",lin("F07A28"),lin("E0601C"),scale=.33,lines=.3,stripes=(lin("F3EBD8"),2.6,.45,"uv"))
RSTR=paneled("red_pink",lin("D8506A"),lin("B02F50"),scale=.33,lines=.3,stripes=(lin("E9A0B8"),1.6,.35,"uv"))
WING=paneled("purple_black",lin("C878D8"),lin("A24FB8"),scale=.3,stripes=((.012,.01,.02),1.75,.5,(.95,0,.32)))
BLK=plain("black",(.012,.012,.016),.35); GUN=plain("gunmetal",(.05,.045,.05),.3,.7); GOLD=plain("gold",lin("D9A24A"),.35,.4)
LIV=textured("barrel_livery",barrel_tex()); CHK=textured("checker",checker_tex(),.6,.03)
GLOW=plain("exhaust",(1,.55,.2),.5,0,6)
# ---------- barrels
def barrel(tag,off):
    c=Vector((0,-BW/2,0))+off
    def ring(x,ins=0,dz=0): 
        return [c+Vector((-x,y-math.copysign(min(ins,abs(y)),y),z*(1-ins*.25)-(dz if z<0 else 0))) for y,z in OCT]
    xs=[(0,0,0),(2.75,0,0),(2.75,.04,0),(9.2,.04,0),(9.3,.28,0),(BL,.28,.0)]
    rs=[ring(*a) for a in xs]; V=[v for r in rs for v in r]; Fs=[];U=[]
    for i in range(len(xs)-1):
        for f in range(8):
            g=(f+1)%8; Fs.append((i*8+f,i*8+g,i*8+8+g,i*8+8+f)); u0,u1=xs[i][0]/BL,xs[i+1][0]/BL; e=.004
            U.append(((u0,(f+e)/8),(u0,(f+1-e)/8),(u1,(f+1-e)/8),(u1,(f+e)/8)))
    Fs.append(tuple(range(40,48))); U.append(((.5,.5),)*8)
    o=mesh("Barrel "+tag,V,Fs,LIV,C_BAR,U,smooth=False)
    # chequered bay: funnel walls + back wall
    r0=ring(0); lip=ring(-.02,.07)
    lip=[c+Vector((.02,y*.98,z*.96)) for y,z in OCT]; bk=[c+Vector((-2.6,y*.80,z*.72)) for y,z in OCT]
    V=r0+lip+bk; Fs=[];U=[];mi=[]; q=6.0
    for f in range(8):
        g=(f+1)%8; Fs.append((f,g,8+g,8+f)); U.append(((0,0),)*4); mi.append(1)
        a,b=OCT[f],OCT[g]
        hz=abs(a[0]-b[0])>=abs(a[1]-b[1]); k=0 if hz else 1
        Fs.append((8+f,8+g,16+g,16+f)); U.append(((a[k]/q,0),(b[k]/q,0),(b[k]/q,2.6/q),(a[k]/q,2.6/q))); mi.append(0)
    Fs.append(tuple(range(16,24))); U.append(tuple((y/q,z/q+.0625) for y,z in OCT)); mi.append(0)
    mesh("Cargo bay "+tag,V,Fs,[CHK,YEL],C_BAR,U,smooth=False,midx=mi)
    # rear collar into the pod, underside keel, antennae and rigging
    it=[]
    for x in np.arange(3.2,BL,.55):
        for s in(-1,1):
            it.append((c+Vector((-x,s*random.uniform(1.6,2.2),-BH/2-.03)),Vector((random.uniform(.08,.25),0,0)),Vector((0,random.uniform(.05,.3),0)),Vector((0,0,.06))))
    boxes("Belly boxes "+tag,it,BLK,C_BAR)
    loft("Keel "+tag,[(-9.4,0,-1.3,.6,.1,5),(-9.8,0,-1.4,1.9,.45,5),(-13.9,0,-1.5,2.2,.7,5)],LIVK,C_BAR,Matrix.Translation(c),n=32)
    for k in range(34):
        x=random.uniform(.4,BL-.3); s=random.choice((1,1,1,-1)); y=s*(BW/2-.05 if x<9.2 else BW/2-.3); z=random.choice((BH/2-cz,-BH/2+cz)); h=random.uniform(.12,.42)
        d=Vector((0,s*.6,.8 if z>0 else -.8)); p=c+Vector((-x,y,z)); 
        tube(f"Antenna {tag}{k}",[p,p+d*h,p+d*h+Vector((random.choice((-1,1))*.2,0,.05))],.014,BLK,C_BAR,sub=1,n=5)
    for y,z in((BW/2+.05,.25),(BW/2+.05,-.3),(1.2,-BH/2-.08),(-.9,-BH/2-.08)):
        tube(f"Rigging {tag}{y}{z}",[c+Vector((-.3,y,z)),c+Vector((-9.,y,z))],.011,GUN,C_BAR,sub=1,n=5)
    return o
LIVK=paneled("keel",lin("56625F"),lin("3C4748"),stripes=((.012,.014,.02),1.1,.45,(1,0,0)))
barrel("near",Vector()); mirror(C_BAR.objects)
# ---------- engine pods
def pod(tag,off):
    c=Vector((0,-BW/2,0))+off; c=c+Vector((-.6,0,0)); T=Matrix.Translation(c)
    # main hull: ribbed dome wrapped round the barrel's tail
    s=[(-12.9,0,-.1,3.0,1.55,5),(-13.1,0,-.1,3.35,1.95,4.5)]
    x=-13.3
    for i,(ry,rz) in enumerate([(3.7,2.3),(4.0,2.55),(4.2,2.75),(4.3,2.85),(4.3,2.9),(4.2,2.85),(3.95,2.7),(3.5,2.4)]):
        s+=[(x,0,-.2,ry-.2,rz-.2,3.2),(x-.05,0,-.2,ry,rz,3.2),(x-.46,0,-.2,ry,rz,3.2),(x-.52,0,-.2,ry-.2,rz-.2,3.2)]; x-=.68
    s+=[(x-.2,0,-.2,2.8,1.9,2.6),(x-.7,0,-.2,1.5,1.1,2.2),(x-.85,0,-.2,.3,.3,2)]
    h=loft("Pod dome "+tag,s,MAG,C_POD,T,n=72); greeble(h,110,.13,.045,RIB,C_POD)
    for i in range(9):
        a=math.radians(28+i*15.5); yy,zz=spow(math.cos(a),2/3.2),spow(math.sin(a),2/3.2)
        tube(f"Crown rib {tag}{i}",[c+Vector((-x_,(w_+.02)*yy,-.2+(h_+.02)*zz)) for x_,w_,h_ in((13.35,3.7,2.3),(14.1,4.0,2.55),(15,4.2,2.8),(16.2,4.3,2.9),(17.4,4.0,2.75),(18.3,3.5,2.4),(18.9,2.8,1.9))],.10,RIB,C_POD,sub=5,n=10)
    # belly
    bs=[(-11.5,0,-1.9,1.2,.3,4),(-11.7,0,-2.0,1.9,.7,4)]
    for i,(ry,cz_,rz) in enumerate([(2.2,-2.3,1.1),(2.45,-2.6,1.4),(2.6,-2.8,1.6),(2.7,-2.9,1.7),(2.7,-2.9,1.7),(2.6,-2.8,1.6),(2.4,-2.7,1.5)]):
        x0=-11.95-i*.9; bs+=[(x0,0,cz_,ry-.12,rz-.12,4),(x0-.06,0,cz_,ry,rz,4),(x0-.72,0,cz_,ry+.05,rz+.05,4),(x0-.78,0,cz_,ry-.12,rz-.12,4)]
    b=loft("Pod belly "+tag,bs+[(-18.5,0,-2.6,1.4,.9,3)],MAGD,C_POD,T,n=64)
    greeble(b,170,.15,.06,MAGD,C_POD)
    for g in (1,-1):
        # stepped flank block with the shield plate
        fl=loft(f"Pod flank {tag}{g}",[(-13.2,g*3.6,-1.4,.5,.7,5),(-13.4,g*3.7,-1.4,.85,1.25,5),(-15.9,g*3.8,-1.5,.95,1.45,5),(-16.1,g*3.8,-1.5,.6,1.1,5)],MAG,C_POD,T,n=40); greeble(fl,70,.12,.08,RIB,C_POD)
        def plate(nm,sz,y,m):
            pts=[(-1,.9),(1,.9),(1,-.2),(.35,-1),(-.35,-1),(-1,-.2)]
            rings(f"{nm}{tag}{g}",[[c+Vector((-14.7+a*sz*.72,g*yy,-1.35+b_*sz)) for a,b_ in pts] for yy in(y,y+.12)],m,C_POD,smooth=False)
        plate("Shield rim ",1.0,4.80,YEL); plate("Shield ",.86,4.86,RIB)
        # wrap-round pipes on the aft shoulder
        for i in range(4):
            q=i*.46; ang=[math.radians(a) for a in range(-55,76,13)]
            tube(f"Pipe {tag}{g}{i}",[c+Vector((-16.7-q,g*(4.55-q*.42)*math.cos(a),-.35+(3.2-q*.32)*math.sin(a))) for a in ang],.25,RIB,C_POD,sub=5,n=14)
        for i in range(3):
            tube(f"Hose {tag}{g}{i}",[c+Vector(v) for v in((-12.6-i*.5,g*2.4,-2.4),(-12.9-i*.5,g*3.15,-3.2-i*.1),(-14-i*.5,g*2.9,-4.3),(-15.2-i*.4,g*2.,-4.6))],.11,RIB,C_POD,n=10)
    # intake nacelle
    N=T@Matrix.Translation((-11.6,0,-4.9))@Matrix.Diagonal((1,.82,.82,1))
    loft("Nacelle "+tag,[(-.6,0,0,.9,.9,2),(-.7,0,0,1.08,1.08,2),(-2.2,0,.05,1.22,1.22,2),(-2.25,0,.05,1.12,1.12,2),(-2.4,0,.05,1.12,1.12,2),(-2.45,0,.05,1.25,1.25,2),(-3.8,0,.1,1.2,1.2,2),(-5.2,0,.2,.85,.85,2),(-5.9,0,.25,.5,.5,2)],PSTR,C_POD,N)
    loft("Intake cowl "+tag,[(-.35,0,0,.62,.62,2),(.12,0,0,.74,.74,2),(.2,0,0,.80,.80,2),(.12,0,0,.88,.88,2),(-.55,0,0,.98,.98,2),(-.6,0,0,.8,.8,2)],YEL,C_POD,N,caps=False)
    loft("Intake throat "+tag,[(.1,0,0,.74,.74,2),(-.4,0,0,.5,.5,2),(-.42,0,0,.1,.1,2)],BLK,C_POD,N)
    loft("Intake spike "+tag,[(.3,0,0,.03,.03,2),(0,0,0,.17,.17,2),(-.4,0,0,.3,.3,2)],YEL,C_POD,N,n=20)
    loft("Nacelle pylon "+tag,[(-1.6,0,-3.9,.3,.5,4),(-2.1,0,-3.8,.6,.9,4),(-4.6,0,-3.7,.7,.9,4),(-5.2,0,-3.6,.4,.5,4)],MAGD,C_POD,T@Matrix.Translation((-10.6,0,.1)))
    # ventral machinery and aft nozzles
    for i,(x,y,z,r,L) in enumerate([(-14.3,1.75,-4.2,.7,1.1),(-14.3,-1.75,-4.2,.7,1.1),(-16.4,1.7,-4.2,.8,1.3),(-16.4,-1.7,-4.2,.8,1.3)]):
        M=T@Matrix.Translation((x,y,z))@Matrix.Rotation(math.pi/2,4,'Y')
        g=loft(f"Ventral tank {tag}{i}",[(-.8,0,0,r*.9,r*.9,2.4),(L*.35,0,0,r,r,2.4),(L*.4,0,0,r*.85,r*.85,2.4),(L*.55,0,0,r*.85,r*.85,2.4),(L*.6,0,0,r*.95,r*.95,2.4),(L*.85,0,0,r*.7,r*.7,2.2),(L,0,0,r*.3,r*.3,2)],MAGD,C_POD,M,n=32); greeble(g,45,.12,.08,MAGD,C_POD)
    for i,(y,z,r) in enumerate([(1.4,-2.6,.85),(-1.4,-2.6,.85),(0,-.2,1.25)]):
        M=T@Matrix.Translation((-18.0 if i<2 else -19.1,y,z))
        loft(f"Nozzle {tag}{i}",[(.8,0,0,r*.6,r*.6,2),(0,0,0,r*.65,r*.65,2),(-.15,0,0,r*.8,r*.8,2),(-1.1,0,0,r,r,2),(-1.05,0,0,r*.88,r*.88,2),(-.2,0,0,r*.5,r*.5,2)],GUN,C_POD,M,n=36,caps=False)
        loft(f"Exhaust {tag}{i}",[(-.6,0,0,r*.74,r*.74,2),(-.72,0,0,r*.72,r*.72,2),(-.78,0,0,r*.4,r*.4,2)],GLOW,C_POD,M,n=36)
    # gold sensor cluster on the crown
    for i in range(5):
        p=c+Vector((-15-i*.55,0,2.6)); hh=random.uniform(.35,.8)
        loft(f"Crown sensor {tag}{i}",[(0,0,0,.2,.2,2),(hh*.5,0,0,.15,.15,2),(hh*.55,0,0,.26,.26,2),(hh,0,0,.12,.12,2)],GOLD,C_POD,Matrix.Translation(p)@Matrix.Rotation(-math.pi/2,4,'Y'),n=16)
pod("near",Vector()); mirror(C_POD.objects)
# ---------- structural beam tying the two pods together
Cn=lambda x,y,z: Vector((x,YC+y,z))
for i,(x,z) in enumerate([(-15.2,.9),(-17.2,.9),(-15.2,-1.6),(-17.2,-1.6)]):
    tube(f"Cross spar {i}",[Cn(x,-2.,z),Cn(x,2.,z)],.3,YSTR,C_POD,sub=1,n=16)
loft("Cross beam",[(-2.,0,0,1.0,1.15,6),(2.,0,0,1.0,1.15,6)],MAGD,C_POD,Matrix.Translation(Cn(-16.2,0,-.35))@Matrix.Rotation(math.pi/2,4,'Z'),n=32)
# ---------- cockpit craft: on the centreline, parallel to the barrels, nose forward
u=1/36.; O=Vector((-11.2,YC,-6.7)); ex,ey,ez=Vector((-1,0,0)),Vector((0,-1,0)),Vector((0,0,1))
KM=Matrix((ex,ey,ez)).transposed().to_4x4(); KM.translation=O     # x tailward, z up
Kp=lambda px,vy,y=0: KM@Vector(((px-640)*u,y,(640-vy)*u))
def S(px,vy,ry,rz,q=2.3,y=0): return ((px-640)*u,y,(640-vy)*u,ry*u,rz*u,q)
hd=loft("Cockpit head",[S(541,642,6,6),S(544,642,20,17),S(553,642,34,28),S(570,642,43,34),S(592,643,46,36,2.6),S(612,645,44,34,2.6),S(622,646,40,30,2.6),S(624,646,34,26,2.6),S(640,647,34,26,2.6)],YEL,C_CRAFT,KM,n=64)
loft("Spine hull",[S(596,628,14,8),S(612,620,38,20),S(635,612,52,32,2.6),S(670,610,62,40,2.6),S(720,606,66,43,2.6),S(770,606,60,38,2.6),S(815,610,42,27,2.4),S(848,618,16,10)],WING,C_CRAFT,KM,n=64)
cw=loft("Lower fuselage",[S(622,662,24,14),S(630,664,36,24,3),S(690,666,38,24,3),S(700,665,31,19,3),S(740,662,32,20,3),S(800,657,26,16,2.6),S(850,655,17,10),S(858,655,12,8)],YEL,C_CRAFT,KM)
tube("Gun barrel",[Kp(850,655),Kp(905,655),Kp(925,655)],[.26,.18,.13],GUN,C_CRAFT,sub=4)
for i,(a,b,r_) in enumerate([(862,868,.28),(880,884,.24),(918,934,.21),(938,944,.26),(946,960,.14)]): tube(f"Gun ring {i}",[Kp(a,655),Kp(b,655)],r_,GUN,C_CRAFT,sub=1)
# decals are ray-projected square-on from the nose or the flank, so both sides match
from mathutils.bvhtree import BVHTree
def decal(name,ob,quad,mat,view="side",nx=10,ny=6,round_=False,lift=.02):
    bv=BVHTree.FromPolygons([v.co for v in ob.data.vertices],[p.vertices for p in ob.data.polygons]); V=[];ok=[]
    d=ex if view=="nose" else ey          # flank decals are made on the +Y side, then mirrored
    for j in range(ny+1):
        for i in range(nx+1):
            s_,t=i/nx,j/ny
            if round_: a_,b_=2*s_-1,2*t-1; s_,t=(a_*math.sqrt(1-b_*b_/2)+1)/2,(b_*math.sqrt(1-a_*a_/2)+1)/2
            a_,b_=[(quad[0][k]*(1-s_)+quad[1][k]*s_)*(1-t)+(quad[3][k]*(1-s_)+quad[2][k]*s_)*t for k in(0,1)]
            o_=KM@Vector((-30,a_*u,(640-b_)*u)) if view=="nose" else KM@Vector(((a_-640)*u,-30,(640-b_)*u))
            h=bv.ray_cast(o_,d); ok.append(h[0] is not None); V.append(h[0]-d*lift if h[0] else o_)
    w=nx+1; Fs=[(j*w+i,j*w+i+1,j*w+w+i+1,j*w+w+i) for j in range(ny) for i in range(nx) if all(ok[k] for k in(j*w+i,j*w+i+1,j*w+w+i+1,j*w+w+i))]
    if Fs: return mesh(name,V,Fs,mat,C_CRAFT)
GLS=plain("canopy_glass",(.01,.012,.03),.08)
rect=lambda x,y,w,h,sk=0:[(x+sk,y),(x+w+sk,y),(x+w,y+h),(x,y+h)]
decal("Canopy centre",hd,[(-6,624),(6,624),(8,638),(-8,638)],GLS,"nose")
decal("Chin port centre",hd,rect(-5,652,10,5),GLS,"nose")
# everything below is built for one side and mirrored to the other
SIDE=set(C_CRAFT.objects)
decal("Canopy inner",hd,[(9,624),(20,626),(23,639),(11,638)],GLS,"nose"); decal("Chin port",hd,rect(9,652,9,5),GLS,"nose")
for i,q_ in enumerate([[(563,628),(577,626),(577,640),(561,640)],[(581,626),(595,626),(595,640),(581,640)],[(599,627),(609,628),(609,640),(599,640)]]): decal(f"Canopy side {i}",hd,q_,GLS)
for i in range(6): decal(f"Head port {i}",hd,rect(566+i*8,651+(i%2)*4,4,3),BLK,nx=4,ny=3)
sh=loft("Shoulder cowl",[S(690,604,6,6,2.6),S(697,602,18,20,2.6),S(722,598,24,29,2.8),S(757,592,24,28,2.8),S(777,588,18,20,2.6),S(786,586,8,8)],YEL,C_CRAFT,KM@Matrix.Translation((0,-1.6,0)))
decal("Emblem ring",sh,rect(741,590,22,16),BLK,nx=14,ny=10,round_=True)
for i,q_ in enumerate([rect(745,593,14,3),rect(744,597,16,2),rect(746,601,12,2)]): decal(f"Emblem bar {i}",sh,q_,YEL,nx=6,ny=2,lift=.035)
for i,q_ in enumerate([rect(712,588,4,17),rect(722,588,4,17),rect(716,595,6,3)]): decal(f"Hull code {i}",sh,q_,BLK,nx=4,ny=4)
for i in range(9): decal(f"Fuselage hatch {i}",cw,rect(650+i*20,658+(i%3)*3,6+(i*5)%7,3+(i%2)*2),BLK,nx=4,ny=2)
# mounts: neck forward and strut aft, from the spine up into each pod's belly
bot,top=Kp(690,600,-.75),Cn(-14.5,4.5,-3.0)
tube("Neck",[bot,bot.lerp(top,.35),bot.lerp(top,.65),top],[.85,.62,.62,.85],YEL,C_CRAFT,sub=6,n=32)
tube("Neck collar",[bot.lerp(top,.46),bot.lerp(top,.54)],.74,BLK,C_CRAFT,sub=1,n=32)
for i,x_ in enumerate((770,795)): tube(f"Orange strut {i}",[Kp(x_,600,-.7),Kp(x_+16,560,-1.9),Cn(-16.3-i*.7,4.0,-3.4)],.15,OSTR,C_CRAFT,sub=4)
# undercarriage, rods and manipulators
tube("Leg front",[Kp(640,680,-.55),Kp(634,706,-.95),Kp(648,732,-1.1)],[.32,.27,.2],MAGD,C_CRAFT)
tube("Leg rear",[Kp(690,682,-.6),Kp(682,708,-1.),Kp(668,732,-1.1)],[.32,.27,.2],YSTR,C_CRAFT)
tube("Leg foot",[Kp(638,734,-1.1),Kp(680,734,-1.1)],.16,MAGD,C_CRAFT,sub=1)
tube("Fuel rod",[Kp(692,690,-.45),Kp(720,696,-.45),Kp(790,688,-.45)],[.13,.2,.16],RSTR,C_CRAFT)
tube("Manipulator arm",[Kp(745,668,-.75),Kp(757,694,-1.25),Kp(778,712,-1.45),Kp(812,712,-1.45),Kp(844,704,-1.45)],[.32,.32,.27,.23,.2],YSTR,C_CRAFT)
tube("Claw upper",[Kp(842,704,-1.45),Kp(846,690,-1.45),Kp(860,683,-1.45),Kp(873,690,-1.45),Kp(875,699,-1.45)],[.17,.15,.13,.1,.05],YSTR,C_CRAFT)
tube("Claw lower",[Kp(842,704,-1.45),Kp(848,718,-1.45),Kp(862,723,-1.45),Kp(875,716,-1.45),Kp(875,706,-1.45)],[.17,.15,.13,.1,.05],YSTR,C_CRAFT)
mirror([o for o in C_CRAFT.objects if o not in SIDE])
exec(open(ENVF).read())
print("objects",len(sc.collection.all_objects),"tris",sum(len(o.data.loop_triangles) or len(o.data.polygons)*2 for o in sc.collection.all_objects if o.type=="MESH"))
