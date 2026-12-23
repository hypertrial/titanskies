import Sigma412
namespace SigmaOverlap

/-- Input is a big-endian byte slice covering 82 bits at offset 2482.
The numerical comparisons use thousandths of the published units. -/
def witness (pos sid donor bytes pad : Nat) (t w d : Int) : Bool :=
  let v := bytes / 2^pad
  let temp := v / 2^13 % 65536
  let speed : Nat := v / 2^29 % 4096
  let direction : Nat := v / 2^41 % 512
  let k := pos / 2 - 1
  pos > 0 && pos ≤ 26 && pos % 2 == 0 &&
  Sigma412.roster[pos-1]? == some sid && Sigma412.roster[k]? == some donor &&
  pad == (8 - (352+k*2597+2482+82)%8)%8 &&
  v / 2^70 % 4096 == 2038 && v / 2^64 % 64 == 9 && v % 64 == 63 &&
  speed < 4095 && direction < 511 && Sigma412.candidate temp == some t &&
  w == (speed:Int)*100 && d == (direction:Int)*1000

end SigmaOverlap

namespace SigmaOverlap

/-- Verify a primary vector from the two byte spans covering 012101 and wind. -/
def primary (pos sid donor tempBytes windBytes : Nat) (t w d : Int) : Bool :=
  let k := pos / 2
  let base := 352+k*2597
  let temp := tempBytes / 2^((8-(base+592)%8)%8) % 65536
  let wind := windBytes / 2^((8-(base+1574)%8)%8)
  let speed : Nat := wind % 4096
  let direction : Nat := wind / 4096 % 512
  pos > 0 && pos ≤ 26 && pos % 2 == 1 &&
  Sigma412.roster[pos-1]? == some sid && Sigma412.roster[k]? == some donor &&
  speed < 4095 && direction < 511 && Sigma412.candidate temp == some t &&
  w == (speed:Int)*100 && d == (direction:Int)*1000

/-- The first 212 bits of the target or donor subset, including IDs and time. -/
def identity (pos sid day hour bytes : Nat) : Bool :=
  let a := 352+(pos-1)*2597
  let v := bytes / 2^((8-(a+212)%8)%8)
  let block := v / 2^205 % 128
  let station := v / 2^195 % 1024
  pos > 0 && pos ≤ 26 && Sigma412.roster[pos-1]? == some sid &&
  block == 26 && block*1000+station == sid &&
  v / 2^21 % 4096 == 2026 && v / 2^17 % 16 == 12 &&
  v / 2^11 % 64 == day && v / 2^6 % 32 == hour && v % 64 == 0

end SigmaOverlap
