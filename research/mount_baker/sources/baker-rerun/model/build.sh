#!/bin/sh
set -eu
cd "$(dirname "$0")"
: "${FC:=gfortran}"
if [ ! -d wrf-hydro-source/.git ]; then
  git clone https://github.com/NCAR/wrf_hydro_nwm_public.git wrf-hydro-source
fi
git -C wrf-hydro-source checkout --detach e7185cbd318e43bfb7796aaa87fc169a3eecaffb
src=wrf-hydro-source/trunk/NDHMS
sed '/End subroutine simp_gw_buck_nhd/q' "$src/Routing/module_GW_baseflow.F" > groundwater.F90
echo 'end module module_GW_baseflow' >> groundwater.F90
sed -E 's/private :: +SNOWWATER/public :: SNOWWATER/' "$src/Land_models/NoahMP/phys/module_sf_noahmplsm.F" > physics.F90
"$FC" -O2 -ffree-line-length-none -DWRF_HYDRO -fallow-argument-mismatch -fPIC -c physics.F90
"$FC" -O2 -ffree-line-length-none -fPIC -c driver.f90 groundwater.F90 experiment.f90
if [ -n "${FC_LIB_DIR:-}" ]; then
  "${CC:-clang}" driver.o groundwater.o physics.o experiment.o -L"$FC_LIB_DIR" -Wl,-rpath,"$FC_LIB_DIR" -lgfortran -o paired
else
  "$FC" driver.o groundwater.o physics.o experiment.o -o paired
fi
cat > channel.F90 <<'END'
module channel
use iso_fortran_env,only:int64
integer,parameter :: my_id=0,linkls_s(1)=[1]
contains
subroutine hydro_stop(s)
character(*) :: s
print *,s
error stop
end subroutine
END
sed -n '/^subroutine SUBMUSKINGCUNGE/,/^END SUBROUTINE SUBMUSKINGCUNGE/p' "$src/Routing/module_channel_routing.F" >> channel.F90
cat >> channel.F90 <<'END'
end module
subroutine mc(n,par,initial,up,lat,output) bind(C)
use channel
implicit none
integer,value :: n
real :: par(7),initial(2),up(0:n),lat(n),output(3,n),depth,q,prev,v,loss
integer :: i
prev=initial(1)
depth=initial(2)
v=0.
do i=1,n
loss=0.
q=prev
call submuskingcunge(q,v,loss,1_int64,up(i-1),up(i),prev,lat(i),300.,par(1),par(2),par(3),par(4),par(5),par(6),par(7),0.1,depth,0.)
output(:,i)=[q,v,depth]
prev=q
enddo
end subroutine
END
"$FC" -ffree-line-length-none -O2 -fPIC -c channel.F90
if [ -n "${FC_LIB_DIR:-}" ]; then
  "${CC:-clang}" -shared channel.o -L"$FC_LIB_DIR" -Wl,-rpath,"$FC_LIB_DIR" -lgfortran -o channel.so
else
  "$FC" -shared channel.o -o channel.so
fi
