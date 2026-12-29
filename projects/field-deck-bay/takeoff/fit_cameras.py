"""Joint 2-photo resection of the deck bay. X right, Y into building, Z up, inches; origin = left jamb corner, wall face, L1 floor."""
import json,sys
import numpy as np
from scipy.optimize import least_squares
names="R D P xl xr F gh sill slb rt rb ct cb bt bb g1 g2 s1 s2 g3 g4".split()
x0=dict(R=235,D=50,P=45,xl=-22,xr=257,F=108,gh=80,sill=3,slb=0,rt=2,rb=-8,ct=36,cb=30,bt=-10,bb=-26,g1=20,g2=48,s1=58,s2=172,g3=183,g4=210)
def pts(p,ys):
    F,P,D,R=p["F"],p["P"],p["D"],p["R"]
    fl=lambda n:(n-1)*F
    A=[]  # (X,Y,Z,axis,u,v,sigma)
    a=lambda X,Y,Z,u,v,s=2.5:A.append((X,Y,Z,u,v,s))
    N=None
    # L3 guard/rim (deck-edge plane)
    a(p["xl"],-P,fl(3)+p["ct"],98,748);a(p["xl"],-P,fl(3)+p["cb"],98,771)
    a(p["xr"],-P,fl(3)+p["ct"],1407,734);a(p["xr"],-P,fl(3)+p["cb"],1407,758)
    a(p["xl"],-P,fl(3)+p["rt"],88,906);a(p["xl"],-P,fl(3)+p["rb"],91,951)
    a(p["xr"],-P,fl(3)+p["rt"],1414,889);a(p["xr"],-P,fl(3)+p["rb"],1417,932)
    a(p["xr"],-P,fl(2)+p["ct"],1438,1254);a(p["xr"],-P,fl(2)+p["cb"],1439,1284)
    a(p["xr"],-P,fl(2)+p["rt"],1446,1424);a(p["xr"],-P,fl(2)+p["rb"],1448,1470)
    # jambs (wall plane): u only
    for Z,u,v in((fl(3)+60,1308,640),(fl(2)+75,1322,1100),(fl(1)+90,1341,1550),(0,1361,1985)): a(R,0,Z,u,N,6)
    for Z,u in((fl(3)+60,250),(fl(2)+75,234),(40,206)): a(0,0,Z,u,N,8)
    # beam at wall plane: v only
    a(R/2,0,fl(3)+p["bt"],N,1014,4);a(R/2,0,fl(3)+p["bb"],N,1085,4)
    a(R*.7,0,fl(2)+p["bt"],N,1515,5);a(R*.7,0,fl(2)+p["bb"],N,1588,4)
    # glass (door plane)
    for n,us in((3,(412,525,None,None,1072,1186)),(2,(403,517,566,1035,1087,1198)),(1,(383,None,543,1050,1098,1220))):
        for k,u in zip(("g1","g2","s1","s2","g3","g4"),us):
            if u: a(p[k],D,fl(n)+50,u,N,4)
    a(p["g1"]+10,D,fl(3)+p["gh"],N,695,4);a(p["g3"]+14,D,fl(3)+p["gh"],N,690,4)
    a(p["g3"]+14,D,fl(2)+p["gh"],N,1138,4);a(p["s2"]-12,D,p["gh"],N,1611,4);a(p["s2"]-12,D,p["sill"],N,1954,4)
    a(p["s2"]-12,D,0,N,1970,4)
    B=[]; b=lambda X,Y,Z,u,v,s=3:B.append((X,Y,Z,u,v,s))
    for k,u3,u2 in(("g1",292,288),("g2",430,436),("s1",483,475),("s2",1055,1062),("g3",1113,1108),("g4",1250,1255)):
        b(p[k],D,fl(3)+50,u3,N,4);b(p[k],D,fl(2)+50,u2,N,4)
    b(p["g1"]+14,D,fl(3)+p["gh"],N,245,5);b(p["s2"]-12,D,fl(3)+p["gh"],N,256,5);b(p["g3"]+14,D,fl(3)+p["gh"],N,253,5)
    b(p["g1"]+14,D,fl(2)+p["gh"],N,803,5);b(p["s2"]-12,D,fl(2)+p["gh"],N,811,5);b(p["g3"]+14,D,fl(2)+p["gh"],N,808,5)
    b(0,0,fl(3)+50,218,N,6);b(0,0,fl(2)+50,225,N,6);b(R,0,fl(3)+60,1425,N,6)
    b(R/2,0,fl(3)+p["bb"],N,771,4)
    return A,B
def proj(c,X,W,H):
    f,cx,cy,cz,yaw,pit,rol=c; f*=1000; X=np.asarray(X,float)-np.array([cx,cy,cz])*10
    c1,s1=np.cos(yaw),np.sin(yaw); x=c1*X[0]-s1*X[1]; y=s1*X[0]+c1*X[1]; z=X[2]
    c2,s2=np.cos(pit),np.sin(pit); d=c2*y+s2*z; up=-s2*y+c2*z
    c3,s3=np.cos(rol),np.sin(rol); r=c3*x+s3*up; q=-s3*x+c3*up
    return W/2+f*r/d, H/2-f*q/d
def res(t,ys,full=False):
    p=dict(zip(names,t[:21])); A,B=pts(p,ys); c1,c2=t[21:28],t[28:35]; out=[]; info=[]
    for lst,c,(W,H) in((A,c1,(1680,2209)),(B,c2,(1659,2212))):
        for X,Y,Z,u,v,s in lst:
            U,V=proj(c,(X,Y,Z),W,H)
            for m,pv in((u,U),(v,V)):
                if m is not None: out.append((pv-m)/s); info.append((pv-m))
    # scale: 96 in plywood sheets, 497 and 498 px wide, ys behind the deck edge
    for n,z,ua,ub in((3,28,538,1035),(2,28,516,1014)):
        xs=t[35 if n==3 else 36]*10; Z=(n-1)*p["F"]+z
        for X,u in((xs,ua),(xs+96,ub)):
            U,_=proj(c2,(X,-p["P"]+ys,Z),1659,2212); out.append((U-u)/1.0)
    # weak priors only where photos carry little information
    out+= [(c2[0]-6)/6,(p["P"]-48)/24,(p["D"]-48)/24,(c1[0]-1.6)/.5]
    return (np.array(out),np.array(info)) if full else np.array(out)
def solve(ys=6,seedd=600,f2=5):
    t0=[x0[n] for n in names]+[1.6,11,-32,5.5,0,.25,0]+[f2,15,-f2*1000/5.18/10,14,0,0,0]+[6,6]
    return least_squares(res,t0,args=(ys,),x_scale="jac",loss="soft_l1",max_nfev=600)
if __name__=="__main__":
    best=min((solve(6,f2=f) for f in(3,6,10,15)),key=lambda r:r.cost)
    J=best.jac; cov=np.linalg.pinv(J.T@J); sd=np.sqrt(np.diag(cov))
    _,i=res(best.x,6,True)
    print("cost",round(best.cost,2),"reproj rms px",round(float(np.sqrt((i**2).mean())),2),"max",round(float(abs(i).max()),1))
    alt=[solve(y).x for y in(0,14)]
    for k,n in enumerate(names): print(f"{n:5s}{best.x[k]:8.1f} ±{sd[k]:.1f}   ys0 {alt[0][k]:7.1f} ys14 {alt[1][k]:7.1f}")
    print("cam319",best.x[21:28].round(3)); print("cam313",best.x[28:35].round(3))
    p=dict(zip(names,best.x)); print("slider glass-to-glass",p["s2"]-p["s1"],"glass h",p["gh"]-p["sill"])
    json.dump(dict(p=p,cam=list(best.x[21:28]),cam2=list(best.x[28:35]),sd=dict(zip(names,sd))),open(sys.path[0]+"/fit_cameras.json","w"),indent=1)
