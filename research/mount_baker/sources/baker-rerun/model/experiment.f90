subroutine wrf_error_fatal(a)
character(*) :: a
print *,a
error stop
end
subroutine wrf_message(a)
character(*) :: a
print *,a
end
program experiment
use module_sf_noahmplsm
use module_GW_baseflow
implicit none
type(noahmp_parameters) :: p
integer :: k,i,isnow,mode,rc,mask(1)
real :: swe,depth,ice(-2:0),liq(-2:0),dz(-2:4),temp(-2:4),zs(-2:4),z(4),sm(4),si(4),fice(-2:0)
real :: sn,rain,bot,flow,p1,p2,air,density,previous,total,dt,layer(3)
real :: zin(1),mx(1),qin(1),qout(1),loss(1),a(1),coef(1),e(1),dummy(1,1)
integer :: melt(-2:0)
p%swe_limit=5000.;p%ssi=.03;p%snow_ret_fac=5.e-5
z=[-.1,-.4,-1.,-2.]
do
 read(*,*,iostat=rc) mode
 if(rc/=0) exit
 if(mode==1)then
 read(*,*) swe,depth,layer,temp(0)
 temp=temp(0);liq=layer;isnow=-3;sm=.1;si=.1;melt=0
 dz=[.05,.2,depth-.25,.1,.3,.6,1.]
 ice=(swe-sum(liq))*dz(-2:0)/depth
 do k=-2,4
 zs(k)=-sum(dz(-2:k))
 enddo
 else if(mode==2)then
 read(*,*) sn,rain,air,density,dt
 fice=ice/(ice+liq);previous=swe
 call snowwater(p,3,4,melt,dt,z,air,sn/density,sn,0.,0.,rain,fice,1,1,isnow,depth,swe,ice,liq,sm,si,temp,zs,dz,bot,flow,p1,p2)
 write(*,*) swe,flow*dt,bot*dt,previous+(sn+rain-flow-bot)*dt-swe-p1-p2
 else if(mode==3)then
 read(*,*) dt,a,coef,e,mx,zin,qin
 dummy=0.;mask=1
 call simp_gw_buck_nhd(1,1,1,1,1,1,dt,dummy,dummy,dummy,dummy,dummy,coef,e,[0.],mx,zin,qout,qin,loss,4,1,1,a,mask,0,1)
 write(*,*) zin,qout
 endif
enddo
end program
