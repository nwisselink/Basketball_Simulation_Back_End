"""Builds data/cbb teams, aliases, conferences and season membership JSON.

Usage: python scripts/build_cbb_data.py [output_dir]   (default: data/cbb)
Edit the team tables below, then rerun. Fails on duplicate ids, abbreviations or aliases.
"""
import json, re, sys
from pathlib import Path

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data" / "cbb"

# (id, display, mascot, abbr, city, state, official, [extra aliases])
# official: None -> "{display} University", "U" -> "University of {display}"
D = {}
def conf(cid, rows):
    D[cid] = rows

conf("acc", [
 ("boston_college","Boston College","Eagles","BC","Chestnut Hill","MA","Boston College",[]),
 ("california","California","Golden Bears","CAL","Berkeley","CA","University of California, Berkeley",["Cal","UC Berkeley","Cal Berkeley"]),
 ("clemson","Clemson","Tigers","CLEM","Clemson","SC",None,[]),
 ("duke","Duke","Blue Devils","DUKE","Durham","NC",None,[]),
 ("florida_state","Florida State","Seminoles","FSU","Tallahassee","FL",None,["Florida St.","Florida St"]),
 ("georgia_tech","Georgia Tech","Yellow Jackets","GT","Atlanta","GA","Georgia Institute of Technology",[]),
 ("louisville","Louisville","Cardinals","LOU","Louisville","KY","U",["UofL"]),
 ("miami_fl","Miami (FL)","Hurricanes","MIA","Coral Gables","FL","University of Miami",["Miami FL","Miami (Fla.)","Miami Florida","Miami-Florida","Miami Hurricanes"]),
 ("nc_state","NC State","Wolfpack","NCSU","Raleigh","NC","North Carolina State University",["N.C. State","North Carolina State","NC St."]),
 ("north_carolina","North Carolina","Tar Heels","UNC","Chapel Hill","NC","University of North Carolina at Chapel Hill",["UNC Chapel Hill","N. Carolina"]),
 ("notre_dame","Notre Dame","Fighting Irish","ND","Notre Dame","IN","University of Notre Dame",[]),
 ("pittsburgh","Pittsburgh","Panthers","PITT","Pittsburgh","PA","U",[]),
 ("smu","SMU","Mustangs","SMU","Dallas","TX","Southern Methodist University",["Southern Methodist"]),
 ("stanford","Stanford","Cardinal","STAN","Stanford","CA",None,[]),
 ("syracuse","Syracuse","Orange","SYR","Syracuse","NY",None,["Cuse"]),
 ("virginia","Virginia","Cavaliers","UVA","Charlottesville","VA","U",[]),
 ("virginia_tech","Virginia Tech","Hokies","VT","Blacksburg","VA","Virginia Polytechnic Institute and State University",["Va. Tech"]),
 ("wake_forest","Wake Forest","Demon Deacons","WAKE","Winston-Salem","NC",None,[]),
])
conf("big_ten", [
 ("illinois","Illinois","Fighting Illini","ILL","Champaign","IL","University of Illinois Urbana-Champaign",["Illini"]),
 ("indiana","Indiana","Hoosiers","IND","Bloomington","IN","Indiana University Bloomington",["IU"]),
 ("iowa","Iowa","Hawkeyes","IOWA","Iowa City","IA","U",[]),
 ("maryland","Maryland","Terrapins","MD","College Park","MD","University of Maryland, College Park",["Terps","UMD"]),
 ("michigan","Michigan","Wolverines","MICH","Ann Arbor","MI","U",[]),
 ("michigan_state","Michigan State","Spartans","MSU","East Lansing","MI",None,["Michigan St."]),
 ("minnesota","Minnesota","Golden Gophers","MINN","Minneapolis","MN","U",["Gophers"]),
 ("nebraska","Nebraska","Cornhuskers","NEB","Lincoln","NE","University of Nebraska-Lincoln",["Huskers"]),
 ("northwestern","Northwestern","Wildcats","NU","Evanston","IL",None,[]),
 ("ohio_state","Ohio State","Buckeyes","OSU","Columbus","OH","The Ohio State University",["Ohio St."]),
 ("oregon","Oregon","Ducks","ORE","Eugene","OR","U",[]),
 ("penn_state","Penn State","Nittany Lions","PSU","University Park","PA","Pennsylvania State University",["Penn St."]),
 ("purdue","Purdue","Boilermakers","PUR","West Lafayette","IN",None,[]),
 ("rutgers","Rutgers","Scarlet Knights","RUTG","Piscataway","NJ","Rutgers University-New Brunswick",[]),
 ("ucla","UCLA","Bruins","UCLA","Los Angeles","CA","University of California, Los Angeles",[]),
 ("usc","USC","Trojans","USC","Los Angeles","CA","University of Southern California",["Southern California","Southern Cal"]),
 ("washington","Washington","Huskies","WASH","Seattle","WA","U",["UW"]),
 ("wisconsin","Wisconsin","Badgers","WIS","Madison","WI","University of Wisconsin-Madison",[]),
])
conf("big_12", [
 ("arizona","Arizona","Wildcats","ARIZ","Tucson","AZ","U",[]),
 ("arizona_state","Arizona State","Sun Devils","ASU","Tempe","AZ",None,["Arizona St."]),
 ("baylor","Baylor","Bears","BAY","Waco","TX",None,[]),
 ("byu","BYU","Cougars","BYU","Provo","UT","Brigham Young University",["Brigham Young"]),
 ("cincinnati","Cincinnati","Bearcats","CIN","Cincinnati","OH","U",["Cincy"]),
 ("colorado","Colorado","Buffaloes","COLO","Boulder","CO","University of Colorado Boulder",["Buffs"]),
 ("houston","Houston","Cougars","HOU","Houston","TX","U",[]),
 ("iowa_state","Iowa State","Cyclones","ISU","Ames","IA",None,["Iowa St."]),
 ("kansas","Kansas","Jayhawks","KU","Lawrence","KS","U",[]),
 ("kansas_state","Kansas State","Wildcats","KSU","Manhattan","KS",None,["K-State","Kansas St."]),
 ("oklahoma_state","Oklahoma State","Cowboys","OKST","Stillwater","OK",None,["Oklahoma St.","Okla. State"]),
 ("tcu","TCU","Horned Frogs","TCU","Fort Worth","TX","Texas Christian University",["Texas Christian"]),
 ("texas_tech","Texas Tech","Red Raiders","TTU","Lubbock","TX",None,[]),
 ("ucf","UCF","Knights","UCF","Orlando","FL","University of Central Florida",["Central Florida"]),
 ("utah","Utah","Utes","UTAH","Salt Lake City","UT","U",[]),
 ("west_virginia","West Virginia","Mountaineers","WVU","Morgantown","WV",None,[]),
])
conf("sec", [
 ("alabama","Alabama","Crimson Tide","ALA","Tuscaloosa","AL","U",["Bama"]),
 ("arkansas","Arkansas","Razorbacks","ARK","Fayetteville","AR","U",[]),
 ("auburn","Auburn","Tigers","AUB","Auburn","AL",None,[]),
 ("florida","Florida","Gators","FLA","Gainesville","FL","U",["UF"]),
 ("georgia","Georgia","Bulldogs","UGA","Athens","GA","U",[]),
 ("kentucky","Kentucky","Wildcats","UK","Lexington","KY","U",[]),
 ("lsu","LSU","Tigers","LSU","Baton Rouge","LA","Louisiana State University",["Louisiana State"]),
 ("mississippi_state","Mississippi State","Bulldogs","MSST","Starkville","MS",None,["Mississippi St.","Miss State","Miss. St."]),
 ("missouri","Missouri","Tigers","MIZ","Columbia","MO","U",["Mizzou"]),
 ("oklahoma","Oklahoma","Sooners","OU","Norman","OK","U",[]),
 ("ole_miss","Ole Miss","Rebels","MISS","Oxford","MS","University of Mississippi",["Mississippi"]),
 ("south_carolina","South Carolina","Gamecocks","SC","Columbia","SC","U",[]),
 ("tennessee","Tennessee","Volunteers","TENN","Knoxville","TN","U",["Vols"]),
 ("texas","Texas","Longhorns","TEX","Austin","TX","University of Texas at Austin",["UT Austin"]),
 ("texas_am","Texas A&M","Aggies","TAMU","College Station","TX","Texas A&M University",["Texas A and M"]),
 ("vanderbilt","Vanderbilt","Commodores","VAN","Nashville","TN",None,["Vandy"]),
])
conf("big_east", [
 ("butler","Butler","Bulldogs","BUT","Indianapolis","IN",None,[]),
 ("uconn","UConn","Huskies","CONN","Storrs","CT","University of Connecticut",["Connecticut"]),
 ("creighton","Creighton","Bluejays","CREI","Omaha","NE",None,[]),
 ("depaul","DePaul","Blue Demons","DEP","Chicago","IL",None,[]),
 ("georgetown","Georgetown","Hoyas","GTWN","Washington","DC",None,[]),
 ("marquette","Marquette","Golden Eagles","MARQ","Milwaukee","WI",None,[]),
 ("providence","Providence","Friars","PROV","Providence","RI","Providence College",[]),
 ("st_johns","St. John's","Red Storm","SJU","Queens","NY","St. John's University",["St. John's (NY)","Saint John's","St. John's NY"]),
 ("seton_hall","Seton Hall","Pirates","HALL","South Orange","NJ",None,[]),
 ("villanova","Villanova","Wildcats","VILL","Villanova","PA",None,["Nova"]),
 ("xavier","Xavier","Musketeers","XAV","Cincinnati","OH",None,[]),
])
conf("wcc", [
 ("gonzaga","Gonzaga","Bulldogs","GONZ","Spokane","WA",None,["Zags"]),
 ("loyola_marymount","Loyola Marymount","Lions","LMU","Los Angeles","CA",None,["Loyola (CA)"]),
 ("pacific","Pacific","Tigers","PAC","Stockton","CA","University of the Pacific",[]),
 ("pepperdine","Pepperdine","Waves","PEPP","Malibu","CA",None,[]),
 ("portland","Portland","Pilots","PORT","Portland","OR","U",[]),
 ("saint_marys","Saint Mary's","Gaels","SMC","Moraga","CA","Saint Mary's College of California",["St. Mary's","Saint Mary's (CA)","St. Mary's (CA)"]),
 ("san_diego","San Diego","Toreros","USD","San Diego","CA","U",[]),
 ("san_francisco","San Francisco","Dons","SF","San Francisco","CA","U",[]),
 ("santa_clara","Santa Clara","Broncos","SCU","Santa Clara","CA",None,[]),
 ("seattle","Seattle U","Redhawks","SEA","Seattle","WA","Seattle University",["Seattle"]),
 ("oregon_state","Oregon State","Beavers","ORST","Corvallis","OR",None,["Oregon St."]),
 ("washington_state","Washington State","Cougars","WSU","Pullman","WA",None,["Wazzu","Washington St."]),
])
conf("mwc", [
 ("air_force","Air Force","Falcons","AF","USAF Academy","CO","United States Air Force Academy",["USAFA"]),
 ("boise_state","Boise State","Broncos","BSU","Boise","ID",None,["Boise St."]),
 ("colorado_state","Colorado State","Rams","CSU","Fort Collins","CO",None,["Colorado St."]),
 ("fresno_state","Fresno State","Bulldogs","FRES","Fresno","CA","California State University, Fresno",["Fresno St."]),
 ("nevada","Nevada","Wolf Pack","NEV","Reno","NV","University of Nevada, Reno",["Nevada-Reno"]),
 ("new_mexico","New Mexico","Lobos","UNM","Albuquerque","NM","U",[]),
 ("san_diego_state","San Diego State","Aztecs","SDSU","San Diego","CA",None,["San Diego St."]),
 ("san_jose_state","San Jose State","Spartans","SJSU","San Jose","CA","San José State University",["San José State","San Jose St."]),
 ("unlv","UNLV","Rebels","UNLV","Las Vegas","NV","University of Nevada, Las Vegas",["Nevada-Las Vegas"]),
 ("utah_state","Utah State","Aggies","USU","Logan","UT",None,["Utah St."]),
 ("wyoming","Wyoming","Cowboys","WYO","Laramie","WY","U",[]),
 ("grand_canyon","Grand Canyon","Antelopes","GCU","Phoenix","AZ",None,["Lopes"]),
])
conf("wac", [
 ("abilene_christian","Abilene Christian","Wildcats","ACU","Abilene","TX",None,[]),
 ("california_baptist","California Baptist","Lancers","CBU","Riverside","CA",None,["Cal Baptist"]),
 ("southern_utah","Southern Utah","Thunderbirds","SUU","Cedar City","UT",None,[]),
 ("tarleton_state","Tarleton State","Texans","TAR","Stephenville","TX",None,["Tarleton","Tarleton St."]),
 ("ut_arlington","UT Arlington","Mavericks","UTA","Arlington","TX","University of Texas at Arlington",["Texas-Arlington","Texas Arlington"]),
 ("utah_tech","Utah Tech","Trailblazers","UTU","St. George","UT",None,["Dixie State"]),
 ("utah_valley","Utah Valley","Wolverines","UVU","Orem","UT",None,[]),
])
conf("aac", [
 ("charlotte","Charlotte","49ers","CLT","Charlotte","NC","University of North Carolina at Charlotte",["UNC Charlotte"]),
 ("east_carolina","East Carolina","Pirates","ECU","Greenville","NC",None,[]),
 ("florida_atlantic","Florida Atlantic","Owls","FAU","Boca Raton","FL",None,[]),
 ("memphis","Memphis","Tigers","MEM","Memphis","TN","U",[]),
 ("north_texas","North Texas","Mean Green","UNT","Denton","TX","U",[]),
 ("rice","Rice","Owls","RICE","Houston","TX",None,[]),
 ("south_florida","South Florida","Bulls","USF","Tampa","FL","U",[]),
 ("temple","Temple","Owls","TEM","Philadelphia","PA",None,[]),
 ("tulane","Tulane","Green Wave","TULN","New Orleans","LA",None,[]),
 ("tulsa","Tulsa","Golden Hurricane","TLSA","Tulsa","OK","U",[]),
 ("uab","UAB","Blazers","UAB","Birmingham","AL","University of Alabama at Birmingham",["Alabama-Birmingham","Alabama Birmingham"]),
 ("utsa","UTSA","Roadrunners","UTSA","San Antonio","TX","University of Texas at San Antonio",["Texas-San Antonio","UT San Antonio"]),
 ("wichita_state","Wichita State","Shockers","WICH","Wichita","KS",None,["Wichita St."]),
])
conf("a10", [
 ("davidson","Davidson","Wildcats","DAV","Davidson","NC","Davidson College",[]),
 ("dayton","Dayton","Flyers","DAY","Dayton","OH","U",[]),
 ("duquesne","Duquesne","Dukes","DUQ","Pittsburgh","PA",None,[]),
 ("fordham","Fordham","Rams","FOR","Bronx","NY",None,[]),
 ("george_mason","George Mason","Patriots","GMU","Fairfax","VA",None,[]),
 ("george_washington","George Washington","Revolutionaries","GW","Washington","DC",None,["GWU"]),
 ("la_salle","La Salle","Explorers","LAS","Philadelphia","PA",None,["LaSalle"]),
 ("loyola_chicago","Loyola Chicago","Ramblers","LUC","Chicago","IL","Loyola University Chicago",["Loyola (IL)","Loyola-Chicago","Loyola IL"]),
 ("rhode_island","Rhode Island","Rams","URI","Kingston","RI","U",[]),
 ("richmond","Richmond","Spiders","RICH","Richmond","VA","U",[]),
 ("saint_josephs","Saint Joseph's","Hawks","JOES","Philadelphia","PA","Saint Joseph's University",["St. Joseph's","Saint Joe's","Saint Joseph's (PA)"]),
 ("saint_louis","Saint Louis","Billikens","SLU","St. Louis","MO","Saint Louis University",["St. Louis"]),
 ("st_bonaventure","St. Bonaventure","Bonnies","SBU","St. Bonaventure","NY","St. Bonaventure University",["Saint Bonaventure"]),
 ("vcu","VCU","Rams","VCU","Richmond","VA","Virginia Commonwealth University",["Virginia Commonwealth"]),
])
conf("cusa", [
 ("fiu","FIU","Panthers","FIU","Miami","FL","Florida International University",["Florida International"]),
 ("jacksonville_state","Jacksonville State","Gamecocks","JVST","Jacksonville","AL",None,["Jax State","Jacksonville St."]),
 ("kennesaw_state","Kennesaw State","Owls","KENN","Kennesaw","GA",None,["Kennesaw St."]),
 ("liberty","Liberty","Flames","LIB","Lynchburg","VA",None,[]),
 ("louisiana_tech","Louisiana Tech","Bulldogs","LT","Ruston","LA",None,["La. Tech"]),
 ("middle_tennessee","Middle Tennessee","Blue Raiders","MTSU","Murfreesboro","TN","Middle Tennessee State University",["Middle Tennessee State","Middle Tenn."]),
 ("new_mexico_state","New Mexico State","Aggies","NMSU","Las Cruces","NM",None,["New Mexico St."]),
 ("sam_houston","Sam Houston","Bearkats","SHSU","Huntsville","TX","Sam Houston State University",["Sam Houston State","Sam Houston St."]),
 ("utep","UTEP","Miners","UTEP","El Paso","TX","University of Texas at El Paso",["Texas-El Paso"]),
 ("western_kentucky","Western Kentucky","Hilltoppers","WKU","Bowling Green","KY",None,[]),
 ("delaware","Delaware","Fightin' Blue Hens","DEL","Newark","DE","U",["Blue Hens"]),
 ("missouri_state","Missouri State","Bears","MOST","Springfield","MO",None,["Missouri St."]),
])
conf("sun_belt", [
 ("appalachian_state","Appalachian State","Mountaineers","APP","Boone","NC",None,["App State","Appalachian St."]),
 ("arkansas_state","Arkansas State","Red Wolves","ARST","Jonesboro","AR",None,["Arkansas St."]),
 ("coastal_carolina","Coastal Carolina","Chanticleers","CCU","Conway","SC",None,[]),
 ("georgia_southern","Georgia Southern","Eagles","GASO","Statesboro","GA",None,[]),
 ("georgia_state","Georgia State","Panthers","GAST","Atlanta","GA",None,["Georgia St."]),
 ("james_madison","James Madison","Dukes","JMU","Harrisonburg","VA",None,[]),
 ("louisiana","Louisiana","Ragin' Cajuns","UL","Lafayette","LA","University of Louisiana at Lafayette",["Louisiana-Lafayette","Louisiana Lafayette","UL Lafayette","ULL"]),
 ("louisiana_monroe","Louisiana-Monroe","Warhawks","ULM","Monroe","LA","University of Louisiana at Monroe",["Louisiana Monroe","UL Monroe"]),
 ("marshall","Marshall","Thundering Herd","MRSH","Huntington","WV",None,[]),
 ("old_dominion","Old Dominion","Monarchs","ODU","Norfolk","VA",None,[]),
 ("south_alabama","South Alabama","Jaguars","USA","Mobile","AL","U",[]),
 ("southern_miss","Southern Miss","Golden Eagles","USM","Hattiesburg","MS","University of Southern Mississippi",["Southern Mississippi"]),
 ("texas_state","Texas State","Bobcats","TXST","San Marcos","TX",None,["Texas St."]),
 ("troy","Troy","Trojans","TROY","Troy","AL",None,[]),
])
conf("mac", [
 ("akron","Akron","Zips","AKR","Akron","OH","U",[]),
 ("ball_state","Ball State","Cardinals","BALL","Muncie","IN",None,["Ball St."]),
 ("bowling_green","Bowling Green","Falcons","BGSU","Bowling Green","OH","Bowling Green State University",["Bowling Green State"]),
 ("buffalo","Buffalo","Bulls","BUFF","Buffalo","NY","University at Buffalo",["UB"]),
 ("central_michigan","Central Michigan","Chippewas","CMU","Mount Pleasant","MI",None,[]),
 ("eastern_michigan","Eastern Michigan","Eagles","EMU","Ypsilanti","MI",None,[]),
 ("kent_state","Kent State","Golden Flashes","KENT","Kent","OH",None,["Kent St."]),
 ("massachusetts","UMass","Minutemen","MASS","Amherst","MA","University of Massachusetts Amherst",["Massachusetts","UMass Amherst"]),
 ("miami_oh","Miami (OH)","RedHawks","M-OH","Oxford","OH","Miami University",["Miami OH","Miami (Ohio)","Miami Ohio","Miami-Ohio"]),
 ("northern_illinois","Northern Illinois","Huskies","NIU","DeKalb","IL",None,[]),
 ("ohio","Ohio","Bobcats","OHIO","Athens","OH","Ohio University",["Ohio U"]),
 ("toledo","Toledo","Rockets","TOL","Toledo","OH","U",[]),
 ("western_michigan","Western Michigan","Broncos","WMU","Kalamazoo","MI",None,[]),
])
conf("mvc", [
 ("belmont","Belmont","Bruins","BEL","Nashville","TN",None,[]),
 ("bradley","Bradley","Braves","BRAD","Peoria","IL",None,[]),
 ("drake","Drake","Bulldogs","DRKE","Des Moines","IA",None,[]),
 ("evansville","Evansville","Purple Aces","EVAN","Evansville","IN","U",[]),
 ("illinois_state","Illinois State","Redbirds","ILST","Normal","IL",None,["Illinois St."]),
 ("indiana_state","Indiana State","Sycamores","INST","Terre Haute","IN",None,["Indiana St."]),
 ("murray_state","Murray State","Racers","MUR","Murray","KY",None,["Murray St."]),
 ("northern_iowa","Northern Iowa","Panthers","UNI","Cedar Falls","IA","U",[]),
 ("southern_illinois","Southern Illinois","Salukis","SIU","Carbondale","IL","Southern Illinois University Carbondale",[]),
 ("uic","UIC","Flames","UIC","Chicago","IL","University of Illinois Chicago",["Illinois-Chicago","Illinois Chicago"]),
 ("valparaiso","Valparaiso","Beacons","VAL","Valparaiso","IN",None,["Valpo"]),
])
conf("horizon", [
 ("cleveland_state","Cleveland State","Vikings","CLEV","Cleveland","OH",None,["Cleveland St."]),
 ("detroit_mercy","Detroit Mercy","Titans","DET","Detroit","MI","University of Detroit Mercy",["Detroit"]),
 ("green_bay","Green Bay","Phoenix","GB","Green Bay","WI","University of Wisconsin-Green Bay",["UW-Green Bay","Wisconsin-Green Bay"]),
 ("iu_indianapolis","IU Indianapolis","Jaguars","IUI","Indianapolis","IN","Indiana University Indianapolis",["IU Indy","IUPUI"]),
 ("milwaukee","Milwaukee","Panthers","MILW","Milwaukee","WI","University of Wisconsin-Milwaukee",["UW-Milwaukee","Wisconsin-Milwaukee"]),
 ("northern_kentucky","Northern Kentucky","Norse","NKU","Highland Heights","KY",None,[]),
 ("oakland","Oakland","Golden Grizzlies","OAK","Rochester","MI",None,[]),
 ("purdue_fort_wayne","Purdue Fort Wayne","Mastodons","PFW","Fort Wayne","IN","Purdue University Fort Wayne",["Fort Wayne","IPFW"]),
 ("robert_morris","Robert Morris","Colonials","RMU","Moon Township","PA",None,[]),
 ("wright_state","Wright State","Raiders","WRST","Dayton","OH",None,["Wright St."]),
 ("youngstown_state","Youngstown State","Penguins","YSU","Youngstown","OH",None,["Youngstown St."]),
])
conf("summit", [
 ("denver","Denver","Pioneers","DEN","Denver","CO","U",[]),
 ("kansas_city","Kansas City","Roos","KC","Kansas City","MO","University of Missouri-Kansas City",["UMKC","Missouri-Kansas City"]),
 ("north_dakota","North Dakota","Fighting Hawks","UND","Grand Forks","ND","U",[]),
 ("north_dakota_state","North Dakota State","Bison","NDSU","Fargo","ND",None,["North Dakota St."]),
 ("omaha","Omaha","Mavericks","OMA","Omaha","NE","University of Nebraska Omaha",["Nebraska-Omaha","Nebraska Omaha"]),
 ("oral_roberts","Oral Roberts","Golden Eagles","ORU","Tulsa","OK",None,[]),
 ("south_dakota","South Dakota","Coyotes","SDAK","Vermillion","SD","U",[]),
 ("south_dakota_state","South Dakota State","Jackrabbits","SDST","Brookings","SD",None,["South Dakota St."]),
 ("st_thomas","St. Thomas","Tommies","STMN","St. Paul","MN","University of St. Thomas",["St. Thomas (MN)","Saint Thomas","St. Thomas-Minnesota"]),
])
conf("big_sky", [
 ("eastern_washington","Eastern Washington","Eagles","EWU","Cheney","WA",None,[]),
 ("idaho","Idaho","Vandals","IDHO","Moscow","ID","U",[]),
 ("idaho_state","Idaho State","Bengals","IDST","Pocatello","ID",None,["Idaho St."]),
 ("montana","Montana","Grizzlies","MONT","Missoula","MT","U",[]),
 ("montana_state","Montana State","Bobcats","MTST","Bozeman","MT",None,["Montana St."]),
 ("northern_arizona","Northern Arizona","Lumberjacks","NAU","Flagstaff","AZ",None,[]),
 ("northern_colorado","Northern Colorado","Bears","UNCO","Greeley","CO","U",[]),
 ("portland_state","Portland State","Vikings","PRST","Portland","OR",None,["Portland St."]),
 ("sacramento_state","Sacramento State","Hornets","SAC","Sacramento","CA","California State University, Sacramento",["Sac State","Sacramento St."]),
 ("weber_state","Weber State","Wildcats","WEB","Ogden","UT",None,["Weber St."]),
])
conf("big_west", [
 ("cal_poly","Cal Poly","Mustangs","CP","San Luis Obispo","CA","California Polytechnic State University",["Cal Poly SLO"]),
 ("cal_state_bakersfield","Cal State Bakersfield","Roadrunners","CSUB","Bakersfield","CA","California State University, Bakersfield",["CSU Bakersfield","Bakersfield"]),
 ("cal_state_fullerton","Cal State Fullerton","Titans","CSUF","Fullerton","CA","California State University, Fullerton",["CSU Fullerton","Fullerton"]),
 ("cal_state_northridge","Cal State Northridge","Matadors","CSUN","Northridge","CA","California State University, Northridge",["CSU Northridge","Northridge"]),
 ("hawaii","Hawaii","Rainbow Warriors","HAW","Honolulu","HI","University of Hawaii at Manoa",["Hawai'i"]),
 ("long_beach_state","Long Beach State","Beach","LBSU","Long Beach","CA","California State University, Long Beach",["Long Beach St.","Cal State Long Beach"]),
 ("uc_davis","UC Davis","Aggies","UCD","Davis","CA","University of California, Davis",["California-Davis"]),
 ("uc_irvine","UC Irvine","Anteaters","UCI","Irvine","CA","University of California, Irvine",["California-Irvine"]),
 ("uc_riverside","UC Riverside","Highlanders","UCR","Riverside","CA","University of California, Riverside",["California-Riverside"]),
 ("uc_san_diego","UC San Diego","Tritons","UCSD","La Jolla","CA","University of California San Diego",["California-San Diego"]),
 ("uc_santa_barbara","UC Santa Barbara","Gauchos","UCSB","Santa Barbara","CA","University of California, Santa Barbara",["California-Santa Barbara"]),
])
conf("southland", [
 ("houston_christian","Houston Christian","Huskies","HCU","Houston","TX",None,["Houston Baptist"]),
 ("incarnate_word","Incarnate Word","Cardinals","UIW","San Antonio","TX","University of the Incarnate Word",[]),
 ("lamar","Lamar","Cardinals","LAM","Beaumont","TX",None,[]),
 ("mcneese","McNeese","Cowboys","MCN","Lake Charles","LA","McNeese State University",["McNeese State","McNeese St."]),
 ("new_orleans","New Orleans","Privateers","UNO","New Orleans","LA","U",[]),
 ("nicholls","Nicholls","Colonels","NICH","Thibodaux","LA","Nicholls State University",["Nicholls State","Nicholls St."]),
 ("northwestern_state","Northwestern State","Demons","NWST","Natchitoches","LA","Northwestern State University",["Northwestern St."]),
 ("southeastern_louisiana","Southeastern Louisiana","Lions","SELA","Hammond","LA",None,["SE Louisiana","SELU"]),
 ("texas_am_corpus_christi","Texas A&M-Corpus Christi","Islanders","AMCC","Corpus Christi","TX","Texas A&M University-Corpus Christi",["TAMU-CC","A&M-Corpus Christi","Texas A&M Corpus Christi","Corpus Christi"]),
 ("east_texas_am","East Texas A&M","Lions","ETAM","Commerce","TX","East Texas A&M University",["Texas A&M-Commerce","A&M-Commerce"]),
 ("stephen_f_austin","Stephen F. Austin","Lumberjacks","SFA","Nacogdoches","TX","Stephen F. Austin State University",["Stephen F Austin"]),
 ("ut_rio_grande_valley","UT Rio Grande Valley","Vaqueros","UTRGV","Edinburg","TX","University of Texas Rio Grande Valley",["Texas-Rio Grande Valley"]),
])
conf("swac", [
 ("alabama_am","Alabama A&M","Bulldogs","AAMU","Normal","AL","Alabama A&M University",[]),
 ("alabama_state","Alabama State","Hornets","ALST","Montgomery","AL",None,["Alabama St."]),
 ("alcorn_state","Alcorn State","Braves","ALCN","Lorman","MS",None,["Alcorn","Alcorn St."]),
 ("arkansas_pine_bluff","Arkansas-Pine Bluff","Golden Lions","UAPB","Pine Bluff","AR","University of Arkansas at Pine Bluff",["Arkansas Pine Bluff"]),
 ("bethune_cookman","Bethune-Cookman","Wildcats","BCU","Daytona Beach","FL",None,["Bethune Cookman"]),
 ("florida_am","Florida A&M","Rattlers","FAMU","Tallahassee","FL","Florida A&M University",[]),
 ("grambling_state","Grambling State","Tigers","GRAM","Grambling","LA",None,["Grambling","Grambling St."]),
 ("jackson_state","Jackson State","Tigers","JKST","Jackson","MS",None,["Jackson St."]),
 ("mississippi_valley_state","Mississippi Valley State","Delta Devils","MVSU","Itta Bena","MS",None,["Mississippi Valley St.","Miss Valley State"]),
 ("prairie_view_am","Prairie View A&M","Panthers","PV","Prairie View","TX","Prairie View A&M University",["Prairie View"]),
 ("southern","Southern","Jaguars","SOU","Baton Rouge","LA","Southern University and A&M College",["Southern University","Southern U"]),
 ("texas_southern","Texas Southern","Tigers","TXSO","Houston","TX",None,[]),
])
conf("meac", [
 ("coppin_state","Coppin State","Eagles","COPP","Baltimore","MD",None,["Coppin St."]),
 ("delaware_state","Delaware State","Hornets","DSU","Dover","DE",None,["Delaware St."]),
 ("howard","Howard","Bison","HOW","Washington","DC",None,[]),
 ("maryland_eastern_shore","Maryland Eastern Shore","Hawks","UMES","Princess Anne","MD","University of Maryland Eastern Shore",["Maryland-Eastern Shore"]),
 ("morgan_state","Morgan State","Bears","MORG","Baltimore","MD",None,["Morgan St."]),
 ("norfolk_state","Norfolk State","Spartans","NORF","Norfolk","VA",None,["Norfolk St."]),
 ("north_carolina_central","North Carolina Central","Eagles","NCCU","Durham","NC",None,["NC Central","N.C. Central"]),
 ("south_carolina_state","South Carolina State","Bulldogs","SCST","Orangeburg","SC",None,["South Carolina St.","SC State"]),
])
conf("ovc", [
 ("eastern_illinois","Eastern Illinois","Panthers","EIU","Charleston","IL",None,[]),
 ("lindenwood","Lindenwood","Lions","LIN","St. Charles","MO",None,[]),
 ("little_rock","Little Rock","Trojans","LR","Little Rock","AR","University of Arkansas at Little Rock",["UALR","Arkansas-Little Rock"]),
 ("morehead_state","Morehead State","Eagles","MORE","Morehead","KY",None,["Morehead St."]),
 ("siu_edwardsville","SIU Edwardsville","Cougars","SIUE","Edwardsville","IL","Southern Illinois University Edwardsville",[]),
 ("southeast_missouri_state","Southeast Missouri State","Redhawks","SEMO","Cape Girardeau","MO",None,["Southeast Missouri","SE Missouri State","Southeast Missouri St."]),
 ("southern_indiana","Southern Indiana","Screaming Eagles","USI","Evansville","IN","U",[]),
 ("tennessee_state","Tennessee State","Tigers","TNST","Nashville","TN",None,["Tennessee St."]),
 ("tennessee_tech","Tennessee Tech","Golden Eagles","TNTC","Cookeville","TN","Tennessee Technological University",[]),
 ("ut_martin","UT Martin","Skyhawks","UTM","Martin","TN","University of Tennessee at Martin",["Tennessee-Martin"]),
 ("western_illinois","Western Illinois","Leathernecks","WIU","Macomb","IL",None,[]),
])
conf("asun", [
 ("austin_peay","Austin Peay","Governors","APSU","Clarksville","TN","Austin Peay State University",[]),
 ("bellarmine","Bellarmine","Knights","BELL","Louisville","KY",None,[]),
 ("central_arkansas","Central Arkansas","Bears","UCA","Conway","AR","U",[]),
 ("eastern_kentucky","Eastern Kentucky","Colonels","EKU","Richmond","KY",None,[]),
 ("florida_gulf_coast","Florida Gulf Coast","Eagles","FGCU","Fort Myers","FL",None,[]),
 ("jacksonville","Jacksonville","Dolphins","JAX","Jacksonville","FL",None,[]),
 ("lipscomb","Lipscomb","Bisons","LIP","Nashville","TN",None,[]),
 ("north_alabama","North Alabama","Lions","UNA","Florence","AL","U",[]),
 ("north_florida","North Florida","Ospreys","UNF","Jacksonville","FL","U",[]),
 ("queens","Queens","Royals","QUC","Charlotte","NC","Queens University of Charlotte",["Queens (NC)"]),
 ("stetson","Stetson","Hatters","STET","DeLand","FL",None,[]),
 ("west_georgia","West Georgia","Wolves","UWG","Carrollton","GA","U",[]),
])
conf("big_south", [
 ("charleston_southern","Charleston Southern","Buccaneers","CHSO","North Charleston","SC",None,[]),
 ("gardner_webb","Gardner-Webb","Runnin' Bulldogs","GWEB","Boiling Springs","NC",None,["Gardner Webb"]),
 ("high_point","High Point","Panthers","HPU","High Point","NC",None,[]),
 ("longwood","Longwood","Lancers","LONG","Farmville","VA",None,[]),
 ("presbyterian","Presbyterian","Blue Hose","PRE","Clinton","SC","Presbyterian College",[]),
 ("radford","Radford","Highlanders","RAD","Radford","VA",None,[]),
 ("unc_asheville","UNC Asheville","Bulldogs","UNCA","Asheville","NC","University of North Carolina Asheville",["NC-Asheville"]),
 ("usc_upstate","USC Upstate","Spartans","UPST","Spartanburg","SC","University of South Carolina Upstate",["South Carolina Upstate","SC Upstate"]),
 ("winthrop","Winthrop","Eagles","WIN","Rock Hill","SC",None,[]),
])
conf("socon", [
 ("chattanooga","Chattanooga","Mocs","UTC","Chattanooga","TN","University of Tennessee at Chattanooga",["UT Chattanooga","Tennessee-Chattanooga"]),
 ("east_tennessee_state","East Tennessee State","Buccaneers","ETSU","Johnson City","TN",None,["East Tennessee St.","East Tenn. St."]),
 ("furman","Furman","Paladins","FUR","Greenville","SC",None,[]),
 ("mercer","Mercer","Bears","MER","Macon","GA",None,[]),
 ("samford","Samford","Bulldogs","SAM","Homewood","AL",None,[]),
 ("the_citadel","The Citadel","Bulldogs","CIT","Charleston","SC","The Citadel, The Military College of South Carolina",["Citadel"]),
 ("unc_greensboro","UNC Greensboro","Spartans","UNCG","Greensboro","NC","University of North Carolina at Greensboro",["NC-Greensboro"]),
 ("vmi","VMI","Keydets","VMI","Lexington","VA","Virginia Military Institute",["Virginia Military"]),
 ("western_carolina","Western Carolina","Catamounts","WCU","Cullowhee","NC",None,[]),
 ("wofford","Wofford","Terriers","WOF","Spartanburg","SC","Wofford College",[]),
])
conf("caa", [
 ("campbell","Campbell","Fighting Camels","CAM","Buies Creek","NC",None,[]),
 ("charleston","Charleston","Cougars","COFC","Charleston","SC","College of Charleston",["CofC","Charleston (SC)"]),
 ("drexel","Drexel","Dragons","DREX","Philadelphia","PA",None,[]),
 ("elon","Elon","Phoenix","ELON","Elon","NC",None,[]),
 ("hampton","Hampton","Pirates","HAMP","Hampton","VA",None,[]),
 ("hofstra","Hofstra","Pride","HOF","Hempstead","NY",None,[]),
 ("monmouth","Monmouth","Hawks","MONM","West Long Branch","NJ",None,[]),
 ("north_carolina_at","North Carolina A&T","Aggies","NCAT","Greensboro","NC","North Carolina A&T State University",["NC A&T","N.C. A&T"]),
 ("northeastern","Northeastern","Huskies","NE","Boston","MA",None,[]),
 ("stony_brook","Stony Brook","Seawolves","STBK","Stony Brook","NY",None,[]),
 ("towson","Towson","Tigers","TOW","Towson","MD",None,[]),
 ("unc_wilmington","UNC Wilmington","Seahawks","UNCW","Wilmington","NC","University of North Carolina Wilmington",["NC-Wilmington"]),
 ("william_mary","William & Mary","Tribe","W&M","Williamsburg","VA","College of William & Mary",["William and Mary"]),
])
conf("america_east", [
 ("albany","UAlbany","Great Danes","ALB","Albany","NY","University at Albany",["Albany","Albany (NY)"]),
 ("binghamton","Binghamton","Bearcats","BING","Vestal","NY",None,[]),
 ("bryant","Bryant","Bulldogs","BRY","Smithfield","RI",None,[]),
 ("maine","Maine","Black Bears","ME","Orono","ME","U",[]),
 ("new_hampshire","New Hampshire","Wildcats","UNH","Durham","NH","U",[]),
 ("njit","NJIT","Highlanders","NJIT","Newark","NJ","New Jersey Institute of Technology",[]),
 ("umass_lowell","UMass Lowell","River Hawks","UML","Lowell","MA","University of Massachusetts Lowell",["Massachusetts-Lowell"]),
 ("umbc","UMBC","Retrievers","UMBC","Baltimore","MD","University of Maryland, Baltimore County",["Maryland-Baltimore County"]),
 ("vermont","Vermont","Catamounts","UVM","Burlington","VT","U",[]),
])
conf("nec", [
 ("central_connecticut","Central Connecticut","Blue Devils","CCSU","New Britain","CT","Central Connecticut State University",["Central Connecticut State","Central Conn. St."]),
 ("chicago_state","Chicago State","Cougars","CHST","Chicago","IL",None,["Chicago St."]),
 ("fairleigh_dickinson","Fairleigh Dickinson","Knights","FDU","Teaneck","NJ",None,[]),
 ("le_moyne","Le Moyne","Dolphins","LEM","Syracuse","NY","Le Moyne College",["LeMoyne"]),
 ("liu","LIU","Sharks","LIU","Brooklyn","NY","Long Island University",["Long Island","LIU Brooklyn"]),
 ("mercyhurst","Mercyhurst","Lakers","MERC","Erie","PA",None,[]),
 ("saint_francis_pa","Saint Francis","Red Flash","SFPA","Loretto","PA","Saint Francis University",["Saint Francis (PA)","St. Francis (PA)","St. Francis PA"]),
 ("stonehill","Stonehill","Skyhawks","STO","Easton","MA","Stonehill College",[]),
 ("wagner","Wagner","Seahawks","WAG","Staten Island","NY","Wagner College",[]),
 ("new_haven","New Haven","Chargers","NHVN","West Haven","CT","U",[]),
])
conf("maac", [
 ("canisius","Canisius","Golden Griffins","CAN","Buffalo","NY",None,[]),
 ("fairfield","Fairfield","Stags","FAIR","Fairfield","CT",None,[]),
 ("iona","Iona","Gaels","IONA","New Rochelle","NY",None,[]),
 ("manhattan","Manhattan","Jaspers","MAN","Bronx","NY","Manhattan University",[]),
 ("marist","Marist","Red Foxes","MRST","Poughkeepsie","NY",None,[]),
 ("merrimack","Merrimack","Warriors","MRMK","North Andover","MA","Merrimack College",[]),
 ("mount_st_marys","Mount St. Mary's","Mountaineers","MSM","Emmitsburg","MD","Mount St. Mary's University",["Mount Saint Mary's","Mt. St. Mary's"]),
 ("niagara","Niagara","Purple Eagles","NIAG","Lewiston","NY",None,[]),
 ("quinnipiac","Quinnipiac","Bobcats","QUIN","Hamden","CT",None,[]),
 ("rider","Rider","Broncs","RID","Lawrenceville","NJ",None,[]),
 ("sacred_heart","Sacred Heart","Pioneers","SHU","Fairfield","CT",None,[]),
 ("saint_peters","Saint Peter's","Peacocks","SPU","Jersey City","NJ","Saint Peter's University",["St. Peter's"]),
 ("siena","Siena","Saints","SIE","Loudonville","NY","Siena University",[]),
])
conf("patriot", [
 ("american","American","Eagles","AMER","Washington","DC","American University",[]),
 ("army","Army","Black Knights","ARMY","West Point","NY","United States Military Academy",["Army West Point"]),
 ("boston_university","Boston University","Terriers","BU","Boston","MA","Boston University",[]),
 ("bucknell","Bucknell","Bison","BUCK","Lewisburg","PA",None,[]),
 ("colgate","Colgate","Raiders","COLG","Hamilton","NY",None,[]),
 ("holy_cross","Holy Cross","Crusaders","HC","Worcester","MA","College of the Holy Cross",[]),
 ("lafayette","Lafayette","Leopards","LAF","Easton","PA","Lafayette College",[]),
 ("lehigh","Lehigh","Mountain Hawks","LEH","Bethlehem","PA",None,[]),
 ("loyola_maryland","Loyola Maryland","Greyhounds","L-MD","Baltimore","MD","Loyola University Maryland",["Loyola (MD)","Loyola-Maryland","Loyola MD"]),
 ("navy","Navy","Midshipmen","NAVY","Annapolis","MD","United States Naval Academy",[]),
])
conf("ivy", [
 ("brown","Brown","Bears","BRWN","Providence","RI",None,[]),
 ("columbia","Columbia","Lions","CLMB","New York","NY",None,[]),
 ("cornell","Cornell","Big Red","COR","Ithaca","NY",None,[]),
 ("dartmouth","Dartmouth","Big Green","DART","Hanover","NH","Dartmouth College",[]),
 ("harvard","Harvard","Crimson","HARV","Cambridge","MA",None,[]),
 ("penn","Penn","Quakers","PENN","Philadelphia","PA","University of Pennsylvania",["Pennsylvania","UPenn"]),
 ("princeton","Princeton","Tigers","PRIN","Princeton","NJ",None,[]),
 ("yale","Yale","Bulldogs","YALE","New Haven","CT",None,[]),
])

CONFERENCES = [
 # id, name, short, power, tourney_teams (None = all members)
 ("acc","Atlantic Coast Conference","ACC",True,15),
 ("big_ten","Big Ten Conference","Big Ten",True,15),
 ("big_12","Big 12 Conference","Big 12",True,None),
 ("sec","Southeastern Conference","SEC",True,None),
 ("big_east","Big East Conference","Big East",True,None),
 ("wcc","West Coast Conference","WCC",False,None),
 ("mwc","Mountain West Conference","Mountain West",False,None),
 ("wac","Western Athletic Conference","WAC",False,None),
 ("aac","American Athletic Conference","American",False,None),
 ("a10","Atlantic 10 Conference","A-10",False,None),
 ("cusa","Conference USA","C-USA",False,10),
 ("sun_belt","Sun Belt Conference","Sun Belt",False,None),
 ("mac","Mid-American Conference","MAC",False,8),
 ("mvc","Missouri Valley Conference","MVC",False,None),
 ("horizon","Horizon League","Horizon",False,None),
 ("summit","Summit League","Summit",False,8),
 ("big_sky","Big Sky Conference","Big Sky",False,None),
 ("big_west","Big West Conference","Big West",False,8),
 ("southland","Southland Conference","Southland",False,8),
 ("swac","Southwestern Athletic Conference","SWAC",False,10),
 ("meac","Mid-Eastern Athletic Conference","MEAC",False,None),
 ("ovc","Ohio Valley Conference","OVC",False,8),
 ("asun","ASUN Conference","ASUN",False,None),
 ("big_south","Big South Conference","Big South",False,None),
 ("socon","Southern Conference","SoCon",False,None),
 ("caa","Coastal Athletic Association","CAA",False,None),
 ("america_east","America East Conference","America East",False,8),
 ("nec","Northeast Conference","NEC",False,8),
 ("maac","Metro Atlantic Athletic Conference","MAAC",False,None),
 ("patriot","Patriot League","Patriot",False,None),
 ("ivy","Ivy League","Ivy",False,4),
]

# Average player rating level for programs in each conference (used when generating rosters).
TALENT = {
 "big_12": 64.5, "sec": 64.5, "big_ten": 64, "acc": 63.5, "big_east": 63.5,
 "wcc": 61.5, "mwc": 61.5, "aac": 61, "a10": 61,
 "mvc": 60, "cusa": 60, "sun_belt": 59.5, "mac": 59.5, "wac": 59,
 "horizon": 58.75, "big_west": 58.75, "caa": 58.75, "socon": 58.75, "ivy": 58.75, "summit": 58.75,
 "big_sky": 58.5, "asun": 58.5, "ovc": 58, "southland": 58, "maac": 58, "big_south": 58,
 "patriot": 58, "america_east": 58,
 "nec": 57, "meac": 56.5, "swac": 56,
}

AMBIGUOUS = {
 "Miami": ["miami_fl","miami_oh"],
 "Loyola": ["loyola_chicago","loyola_maryland","loyola_marymount"],
 "Carolina": ["north_carolina","south_carolina","coastal_carolina"],
 "UT": ["texas","tennessee","utah"],
 "St. Francis": ["saint_francis_pa"],  # only one left in D1 since St. Francis Brooklyn dropped
 "Saint Francis": ["saint_francis_pa"],
 "USC": ["usc","south_carolina"],
 "UNC": ["north_carolina"],
 "Texas A&M CC": ["texas_am_corpus_christi"],
 "Columbia": ["columbia"],
}
# entries above with a single candidate are fine to resolve; keep only real ambiguities
AMBIGUOUS = {k: v for k, v in AMBIGUOUS.items() if len(v) > 1}

def norm(s):
    s = s.lower().replace("&", "")
    s = re.sub(r"[^a-z0-9]+", "", s)
    return s

teams, aliases, membership = [], {}, {}
seen_norm = {}
errors = []
for cid, rows in D.items():
    membership[cid] = []
    for (tid, name, mascot, abbr, city, st, official, extra) in rows:
        if official is None:
            official = f"{name} University"
        elif official == "U":
            official = f"University of {name}"
        teams.append({
            "id": tid, "name": name, "mascot": mascot, "abbreviation": abbr,
            "full_name": f"{name} {mascot}", "school": official,
            "location": {"city": city, "state": st},
        })
        membership[cid].append(tid)
        al = []
        for a in [name, f"{name} {mascot}", official, abbr] + extra:
            if a not in al:
                al.append(a)
        aliases[tid] = al
        for a in al:
            n = norm(a)
            if n in seen_norm and seen_norm[n] != tid:
                errors.append(f"alias collision: {a!r} -> {tid} vs {seen_norm[n]}")
            seen_norm[n] = tid

# ambiguous keys must not resolve to a single team via the alias table
for k in list(AMBIGUOUS):
    if norm(k) in seen_norm:
        # USC is the Trojans' abbreviation; keep it resolvable, drop from ambiguous
        print(f"note: ambiguous key {k!r} is also an alias of {seen_norm[norm(k)]}; dropping from ambiguous list")
        del AMBIGUOUS[k]

ids = [t["id"] for t in teams]
abbrs = [t["abbreviation"] for t in teams]
assert len(ids) == len(set(ids)), "dup ids"
dupa = {a for a in abbrs if abbrs.count(a) > 1}
assert not dupa, dupa
if errors:
    print("\n".join(errors)); sys.exit(1)
print("teams:", len(teams))
print({c: len(m) for c, m in membership.items()})

teams.sort(key=lambda t: t["id"])

def dump(rel, obj):
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")

dump("teams/teams.json", {
    "schema": "cbb.teams/v1",
    "description": "Permanent identity of every NCAA Division I men's basketball program. Conference membership is season-specific and lives in seasons/<season>/conferences.json.",
    "count": len(teams),
    "teams": teams,
})
dump("teams/aliases.json", {
    "schema": "cbb.aliases/v1",
    "description": "Every known spelling of each team. Match by normalized key: lowercase, drop '&', strip every non-alphanumeric character (so 'St. John's (NY)' -> 'stjohnsny'). Each normalized alias maps to exactly one team id.",
    "normalization": {"lowercase": True, "remove_chars": "&", "strip_non_alphanumeric": True},
    "aliases": {tid: aliases[tid] for tid in sorted(aliases)},
    "ambiguous": AMBIGUOUS,
})
dump("conferences/conferences.json", {
    "schema": "cbb.conferences/v1",
    "description": "Conference definitions. Members are not listed here; see seasons/<season>/conferences.json.",
    "conferences": [
        {"id": cid, "name": nm, "short_name": sh, "power_conference": pw,
         "talent_mean": TALENT[cid],
         "auto_bid": True,
         "tournament": {"format": "single_elimination", "teams": tt if tt else "all", "reseed": False}}
        for (cid, nm, sh, pw, tt) in CONFERENCES
    ],
})
dump("seasons/2025-26/conferences.json", {
    "schema": "cbb.season_conferences/v1",
    "season": "2025-26",
    "team_count": len(teams),
    "conferences": {cid: sorted(m) for cid, m in membership.items()},
})
