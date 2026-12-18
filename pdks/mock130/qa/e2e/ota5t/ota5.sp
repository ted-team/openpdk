* mock130, from SI auLvs
.subckt ota5 inn inp out vbias vdd vss
MM5 net15 vbias vss vss nch W=2u L=0.4u
MM2 out inn net15 vss nch W=2u L=0.4u
MM1 net13 inp net15 vss nch W=2u L=0.4u
MM4 out net13 vdd vdd pch W=4u L=0.4u
MM3 net13 net13 vdd vdd pch W=4u L=0.4u
.ENDS
