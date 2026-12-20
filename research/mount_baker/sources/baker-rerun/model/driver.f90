module module_UDMAP
! No spatial mapping used in channelBucket_only mode
type :: entry
 integer :: ncell,cell_i(1),cell_j(1)
 real :: cellWeight(1)
end type
integer :: LNUMRSL=0
type(entry) :: LUDRSL(1)
end module
