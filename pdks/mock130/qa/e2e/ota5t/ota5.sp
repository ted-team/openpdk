* mock130, from SI auLvs
.subckt ota5 inn inp out vbias vdd vss
MM5 net14 vbias vss vss nch W=4.8u L=0.52u M=1
MM2 out inn net14 vss nch W=6.4u L=0.52u M=1
MM1 net16 inp net14 vss nch W=6.4u L=0.52u M=1
MM4 out net16 vdd vdd pch W=4.8u L=0.52u M=1
MM3 net16 net16 vdd vdd pch W=4.8u L=0.52u M=1
.ENDS
