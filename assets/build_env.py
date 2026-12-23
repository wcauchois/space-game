# Camera, lights and procedural nebula world (run by build_ship.py)
cam=bpy.data.objects.new("Painting camera",bpy.data.cameras.new("SS_cam")); C_ENV.objects.link(cam); sc.camera=cam
cam.matrix_world=Matrix.Translation(CAM)@R.to_4x4(); cam.data.sensor_width=36; cam.data.lens=F*36/1000; cam.data.clip_end=500
sc.render.resolution_x,sc.render.resolution_y=2000,1498
sc.view_settings.view_transform="Standard"
def sun(n,d,e,c,a=1.5):
    l=bpy.data.lights.new("SS_"+n,"SUN"); l.energy=e; l.color=c; l.angle=math.radians(a); o=bpy.data.objects.new(n,l); C_ENV.objects.link(o)
    o.rotation_euler=(R@Vector(d)).to_track_quat('Z','Y').to_euler(); return o     # d: camera-space direction towards the light
sun("Key sun",(.62,.62,.9),4.6,(1,.96,.88)); sun("Nebula bounce",(.3,-.8,.35),1.0,(.72,.80,.85),40); sun("Bay fill",(-.6,.1,.8),.35,(.95,.95,1),20)
sun("Green rim",(-.7,-.25,-.7),1.2,(.75,1,.55),5)
w=bpy.data.worlds.new("SS_nebula"); sc.world=w; w.use_nodes=True; W=Mat.__new__(Mat); W.t=w.node_tree
bg=next(n for n in W.t.nodes if n.type=="BACKGROUND"); tc=W.n("ShaderNodeTexCoord"); D=tc.outputs["Generated"]
def dot(v):
    d=W.n("ShaderNodeVectorMath",operation="DOT_PRODUCT"); d.inputs[1].default_value=R@Vector(v); W.l(D,d.inputs[0]); return d.outputs["Value"]
x,y=dot((1,0,0)),dot((0,1,0))
def noise(sc_,det=8,ro=.55,dist=.0,off=0,stretch=None):
    mp=W.n("ShaderNodeMapping",vector_type="TEXTURE"); mp.inputs["Location"].default_value=(off,off*.7,off*.3)
    if stretch: mp.inputs["Rotation"].default_value=(R@Matrix.Rotation(math.radians(38),3,'Z')).to_euler(); mp.inputs["Scale"].default_value=stretch
    W.l(D,mp.inputs[0]); n=W.n("ShaderNodeTexNoise"); W.l(mp.outputs[0],n.inputs["Vector"])
    for k,v in(("Scale",sc_),("Detail",det),("Roughness",ro),("Distortion",dist)): n.inputs[k].default_value=v
    return n.outputs[0]
def step(v,a,b):
    m=W.n("ShaderNodeMapRange",interpolation_type="SMOOTHSTEP"); m.inputs["From Min"].default_value=a; m.inputs["From Max"].default_value=b; W.l(v,m.inputs["Value"]); return m.outputs[0]
def ramp(v,stops):
    r=W.n("ShaderNodeValToRGB"); e=r.color_ramp.elements
    while len(e)<len(stops): e.new(.5)
    for q,(p,c) in zip(e,stops): q.position=p; q.color=(*c,1)
    W.l(v,r.inputs[0]); return r.outputs[0]
M=W.math
big=noise(2.2,6,.55,.4,3); fine=noise(4.6,13,.60,.9,8,(1.35,.85,1))
# coverage: everything right of / below a diagonal, like the painting
cov=M("ADD",M("ADD",M("MULTIPLY",x,1.0),M("MULTIPLY",y,-.95)),M("MULTIPLY",M("SUBTRACT",M("ADD",M("MULTIPLY",big,.6),M("MULTIPLY",fine,.4)),.5),1.3))
mask=step(cov,.05,.19)
cloud=ramp(fine,[(.30,lin("4A2C1A")),(.41,lin("94552A")),(.50,lin("D98A42")),(.58,lin("F0B46A")),(.70,lin("FCE6B8"))])
olive=ramp(noise(4.4,13,.62,.9,21,(1.5,.8,1)),[(.36,lin("20261C")),(.5,lin("6E6A40")),(.64,lin("D2C088"))])
cloud=W.mix(step(M("ADD",x,M("MULTIPLY",y,.6)),.0,-.36),cloud,olive)
sky=ramp(noise(2.6,9,.6,.3,14),[(.40,lin("0A0A14")),(.52,lin("1F1E27")),(.62,lin("5A4936")),(.74,lin("A07C50"))])
grn=M("MULTIPLY",step(M("ABSOLUTE",M("ADD",M("SUBTRACT",M("MULTIPLY",x,.8),M("MULTIPLY",y,.55)),.09)),.13,.0),M("MULTIPLY",step(y,.12,.34),step(big,.35,.6)))
sky=W.mix(M("MULTIPLY",grn,.5),sky,lin("4F9A2C"))
vo=W.n("ShaderNodeTexVoronoi"); vo.inputs["Scale"].default_value=55; W.l(D,vo.inputs["Vector"])
wn=W.n("ShaderNodeSeparateColor"); W.l(vo.outputs["Color"],wn.inputs[0])
st=M("MULTIPLY",step(vo.outputs["Distance"],.075,.02),step(wn.outputs[0],.80,1.))
sky=W.mix(st,sky,(1,.97,.9)); col=W.mix(mask,sky,cloud)
# rising star with irregular rays
sd=Vector(((175-500)/F,(374.5-525)/F,-1)).normalized(); dx,dy=M("SUBTRACT",x,sd.x),M("SUBTRACT",y,sd.y); front=M("GREATER_THAN",dot((0,0,-1)),0.)
rr=M("SQRT",M("ADD",M("MULTIPLY",dx,dx),M("MULTIPLY",dy,dy))); an=M("ARCTAN2",dy,dx)
n1=W.n("ShaderNodeTexNoise",noise_dimensions="1D"); W.l(M("MULTIPLY",an,2.2),n1.inputs["W"]); n1.inputs["Detail"].default_value=1
rays=M("MULTIPLY",step(n1.outputs[0],.56,.95),M("EXPONENT",M("MULTIPLY",rr,-17.)))
glow=M("ADD",M("MULTIPLY",M("EXPONENT",M("MULTIPLY",rr,-150.)),5.),M("ADD",M("MULTIPLY",rays,1.2),M("MULTIPLY",M("EXPONENT",M("MULTIPLY",rr,-12.)),.22)))
col=W.mix(M("MULTIPLY",glow,front),col,lin("F0F59A"),"ADD")
next(n for n in W.t.nodes if n.type=="MIX" and n.blend_type=="ADD").clamp_factor=False
lp=W.n("ShaderNodeLightPath"); W.l(col,bg.inputs[0]); W.l(M("MULTIPLY_ADD",lp.outputs["Is Camera Ray"],.45,.55),bg.inputs[1])
