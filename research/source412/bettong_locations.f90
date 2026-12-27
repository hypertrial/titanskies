! Independent NCEPLIBS decoder of the weather projection, one source cycle.
program weather
 use moda_usrint, only: val,nval,inv
 use moda_tables, only: tag
 implicit none
 integer ireadmg,ireadsb,ibfms,date,lun,il,im,k,n,ids(7),h,p(30),q(30),j,iret
 integer wx(4),stat,msgno,subno,mask
 character(8) subset,seq,org,buh,vc
 character(1024) filename,line
 real(8) v,a(3,1),wind(8,1)
 equivalence(v,vc)
 call get_command_argument(1,filename)
 open(20,file=trim(filename),form='unformatted',status='old',iostat=stat)
 if(stat/=0)error stop 'open failure'
 msgno=0
 call datelen(10)
 call openbf(20,'IN',20)
 call status(20,lun,il,im)
 do while(ireadmg(20,subset,date)==0)
  if(subset/='NC000101')cycle
  msgno=msgno+1; subno=0
  do while(ireadsb(20)==0)
   subno=subno+1
   ids=-1; seq='-'; org='-'; buh='-'; n=0; h=-999; wx=-1
   do k=1,nval(lun)
    v=val(k,lun)
    select case(tag(inv(k,lun)))
    case('WMOB','WMOS','YEAR','MNTH','DAYS','HOUR','MINU')
     j=index('WMOBWMOSYEARMNTHDAYSHOURMINU',trim(tag(inv(k,lun))))/4+1
     if(ibfms(v)==0)ids(j)=nint(v)
    case('SEQNUM')
     seq=vc
    case('BORG')
     org=vc
    case('BUHD')
     buh=vc
    case('TPHR')
     h=-999
     if(ibfms(v)==0)h=-nint(v)
    case('TOPC')
     n=n+1
     if(n>30)error stop 'too many rain values'
     p(n)=h; q(n)=-9999
     if(ibfms(v)==0)q(n)=nint(v*10)
     h=-999
    end select
   enddo
   mask=0
   do k=1,7
    if(ids(k)<0)mask=ibset(mask,k-1)
   enddo
   write(*,'(i0,1x,i0,1x,i0,1x)',advance='no')msgno,subno,mask
   if(mask/=0)then
    write(*,'(a)')'-'
    cycle
   endif
   call ufbint(20,a,3,1,iret,'TMDB WSPD PRES')
   if(iret/=1)error stop 'missing weather sequence'
   if(ibfms(a(1,1))==0)wx(1)=nint(a(1,1)*100)
   if(ibfms(a(2,1))==0)wx(2)=nint(a(2,1)*10)
   if(ibfms(a(3,1))==0)wx(3)=nint(a(3,1)/10)
   call ufbseq(20,wind,8,1,iret,'BSYWND1')
   if(iret/=1)error stop 'missing wind sequence'
   if(ibfms(wind(5,1))==0)wx(4)=nint(wind(5,1))+2048
   write(line,'(i5.5,1x,i4.4,4i2.2,3(1x,a),*(1x,i0))') &
      ids(1)*1000+ids(2),ids(3:7),trim(org),trim(buh),trim(seq),(p(j),q(j),j=1,n)
   write(*,'(a,4("|",i0))')trim(line),wx
  enddo
 enddo
 call closbf(20)
end program weather
