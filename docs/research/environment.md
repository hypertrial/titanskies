# Environmental Product Diagnostics

The local research adapter reads GOES ABI full-disk land and sea temperature,
cloud height and temperature, aerosol optical depth, and rainfall rates. It
hashes the source file and reads raw packed values in bounded chunks. It
recalculates extrema and a mean for encoded-valid values with DQF zero.

The DQF-zero population is a diagnostic. Product-specific scalar populations,
clipping behavior, rounding and uncertainty have not been established. Pixel
statistics remain exploratory and are not classified as contradictions. An
independent h5py implementation cross-checks the raw array statistics.

When matching `cell_methods` identify the same population and all three scalar
values are valid, the adapter checks minimum ≤ mean ≤ maximum under a full
neighboring float32 value on either side, after an independent scalar read.
The resulting SMT-LIB and digest are replayable. A consistent result applies
only to this ordering constraint. An impossible ordering remains exploratory
until the full population interpretation has been reviewed. Aerosol land and
water ordering are checked separately, without asserting that the grid-wide
DQF-zero population represents either surface.

For land and sea temperature and rainfall, the adapter compares the documented
count scalar to the DQF-zero, encoded-valid count after both readers agree. A
matching count is a narrowly scoped consistency check. A mismatch is exploratory
because the producer may use additional selection or missing-data rules. The
sealed count record replays only the integer equality. It cannot establish the
source population or independently regenerate the count from the original file.

Standard-deviation and outlier checks, complete pixel-statistic uncertainty
bounds and independently replayable source-to-calculation proofs are not yet
implemented. The synthetic and six downloaded sample files exercise the code,
but product-specific policy and archived version review remain required before
the adapter can support formal scientific contradictions.
