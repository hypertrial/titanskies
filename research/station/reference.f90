program reference
 use moda_usrint, only: val,nval,inv
 use moda_tables, only: tag
 implicit none
 integer ireadmg,ireadsb,ibfms,date,lun,il,im,k,j,x(15),counts(15)
 character(8) subset
 character(8),parameter :: names(15)=[character(8)::'WMOB','WMOS','YEAR','MNTH','DAYS','HOUR','MINU', &
  'TMDB','WSPD','PRES','HSMSL','HBMSL','PMSL','CORN','TPMI']
 integer,parameter :: scale(15)=[1,1,1,1,1,1,1,100,10,1,10,10,1,1,1]
 character(1024) filename
 real(8) v
 call get_command_argument(1,filename)
 open(20,file=trim(filename),form='unformatted',status='old')
 call datelen(10)
 call openbf(20,'IN',20)
 call status(20,lun,il,im)
 do while(ireadmg(20,subset,date)==0)
  if (subset/='NC000101')cycle
  do while(ireadsb(20)==0)
   x=-999999; counts=0
   do k=1,nval(lun)
    v=val(k,lun)
    do j=1,15
     if(tag(inv(k,lun))/=names(j))cycle
     counts(j)=counts(j)+1
     if(ibfms(v)==0)x(j)=nint(v*scale(j))
     exit
    enddo
   enddo
   if(any(counts(:10)/=1))error stop 'ambiguous descriptor'
   write(*,'(*(i0,:,","))')x
  enddo
 enddo
 call closbf(20)
end program
