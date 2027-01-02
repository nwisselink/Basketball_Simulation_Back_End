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
 ("chestnut_hill","Boston College","Eagles","BC","Chestnut Hill","MA","Boston College",[]),
 ("berkeley","California","Golden Bears","CAL","Berkeley","CA","University of California, Berkeley",["Cal","UC Berkeley","Cal Berkeley"]),
 ("fort_hill","Clemson","Tigers","CLEM","Clemson","SC",None,[]),
 ("durham","Duke","Blue Devils","DUKE","Durham","NC",None,[]),
 ("tallahassee_state","Florida State","Seminoles","FSU","Tallahassee","FL",None,["Florida St.","Florida St"]),
 ("atlanta_tech","Georgia Tech","Yellow Jackets","GT","Atlanta","GA","Georgia Institute of Technology",[]),
 ("derby_city","Louisville","Cardinals","LOU","Louisville","KY","U",["UofL"]),
 ("coral_gables","Miami (FL)","Hurricanes","MIA","Coral Gables","FL","University of Miami",["Miami FL","Miami (Fla.)","Miami Florida","Miami-Florida","Miami Hurricanes"]),
 ("raleigh_state","NC State","Wolfpack","NCSU","Raleigh","NC","North Carolina State University",["N.C. State","North Carolina State","NC St."]),
 ("chapel_hill","North Carolina","Tar Heels","UNC","Chapel Hill","NC","University of North Carolina at Chapel Hill",["UNC Chapel Hill","N. Carolina"]),
 ("south_bend","Notre Dame","Fighting Irish","ND","Notre Dame","IN","University of Notre Dame",[]),
 ("three_rivers","Pittsburgh","Panthers","PITT","Pittsburgh","PA","U",[]),
 ("hilltop_dallas","SMU","Mustangs","SMU","Dallas","TX","Southern Methodist University",["Southern Methodist"]),
 ("palo_alto","Stanford","Cardinal","STAN","Stanford","CA",None,[]),
 ("salt_city","Syracuse","Orange","SYR","Syracuse","NY",None,["Cuse"]),
 ("charlottesville","Virginia","Cavaliers","UVA","Charlottesville","VA","U",[]),
 ("blacksburg_tech","Virginia Tech","Hokies","VT","Blacksburg","VA","Virginia Polytechnic Institute and State University",["Va. Tech"]),
 ("old_salem","Wake Forest","Demon Deacons","WAKE","Winston-Salem","NC",None,[]),
])
conf("big_ten", [
 ("champaign","Illinois","Fighting Illini","ILL","Champaign","IL","University of Illinois Urbana-Champaign",["Illini"]),
 ("bloomington","Indiana","Hoosiers","IND","Bloomington","IN","Indiana University Bloomington",["IU"]),
 ("iowa_city","Iowa","Hawkeyes","IOWA","Iowa City","IA","U",[]),
 ("college_park","Maryland","Terrapins","MD","College Park","MD","University of Maryland, College Park",["Terps","UMD"]),
 ("ann_arbor","Michigan","Wolverines","MICH","Ann Arbor","MI","U",[]),
 ("lansing_state","Michigan State","Spartans","MSU","East Lansing","MI",None,["Michigan St."]),
 ("twin_cities","Minnesota","Golden Gophers","MINN","Minneapolis","MN","U",["Gophers"]),
 ("lincoln","Nebraska","Cornhuskers","NEB","Lincoln","NE","University of Nebraska-Lincoln",["Huskers"]),
 ("evanston","Northwestern","Wildcats","NU","Evanston","IL",None,[]),
 ("columbus_state","Ohio State","Buckeyes","OSU","Columbus","OH","The Ohio State University",["Ohio St."]),
 ("eugene","Oregon","Ducks","ORE","Eugene","OR","U",[]),
 ("happy_valley_state","Penn State","Nittany Lions","PSU","University Park","PA","Pennsylvania State University",["Penn St."]),
 ("west_lafayette","Purdue","Boilermakers","PUR","West Lafayette","IN",None,[]),
 ("raritan","Rutgers","Scarlet Knights","RUTG","Piscataway","NJ","Rutgers University-New Brunswick",[]),
 ("westwood","UCLA","Bruins","UCLA","Los Angeles","CA","University of California, Los Angeles",[]),
 ("exposition_park","USC","Trojans","USC","Los Angeles","CA","University of Southern California",["Southern California","Southern Cal"]),
 ("montlake","Washington","Huskies","WASH","Seattle","WA","U",["UW"]),
 ("madison","Wisconsin","Badgers","WIS","Madison","WI","University of Wisconsin-Madison",[]),
])
conf("big_12", [
 ("tucson","Arizona","Wildcats","ARIZ","Tucson","AZ","U",[]),
 ("tempe_state","Arizona State","Sun Devils","ASU","Tempe","AZ",None,["Arizona St."]),
 ("brazos_baptist","Baylor","Bears","BAY","Waco","TX",None,[]),
 ("wasatch_valley","BYU","Cougars","BYU","Provo","UT","Brigham Young University",["Brigham Young"]),
 ("river_queen","Cincinnati","Bearcats","CIN","Cincinnati","OH","U",["Cincy"]),
 ("boulder","Colorado","Buffaloes","COLO","Boulder","CO","University of Colorado Boulder",["Buffs"]),
 ("bayou_city","Houston","Cougars","HOU","Houston","TX","U",[]),
 ("ames_state","Iowa State","Cyclones","ISU","Ames","IA",None,["Iowa St."]),
 ("lawrence","Kansas","Jayhawks","KU","Lawrence","KS","U",[]),
 ("manhattan_state","Kansas State","Wildcats","KSU","Manhattan","KS",None,["K-State","Kansas St."]),
 ("stillwater_state","Oklahoma State","Cowboys","OKST","Stillwater","OK",None,["Oklahoma St.","Okla. State"]),
 ("fort_worth_christian","TCU","Horned Frogs","TCU","Fort Worth","TX","Texas Christian University",["Texas Christian"]),
 ("lubbock_tech","Texas Tech","Red Raiders","TTU","Lubbock","TX",None,[]),
 ("orlando","UCF","Knights","UCF","Orlando","FL","University of Central Florida",["Central Florida"]),
 ("salt_lake","Utah","Utes","UTAH","Salt Lake City","UT","U",[]),
 ("morgantown","West Virginia","Mountaineers","WVU","Morgantown","WV",None,[]),
])
conf("sec", [
 ("tuscaloosa","Alabama","Crimson Tide","ALA","Tuscaloosa","AL","U",["Bama"]),
 ("fayetteville","Arkansas","Razorbacks","ARK","Fayetteville","AR","U",[]),
 ("loveliest_plains","Auburn","Tigers","AUB","Auburn","AL",None,[]),
 ("gainesville","Florida","Gators","FLA","Gainesville","FL","U",["UF"]),
 ("athens","Georgia","Bulldogs","UGA","Athens","GA","U",[]),
 ("lexington","Kentucky","Wildcats","UK","Lexington","KY","U",[]),
 ("baton_rouge","LSU","Tigers","LSU","Baton Rouge","LA","Louisiana State University",["Louisiana State"]),
 ("starkville_state","Mississippi State","Bulldogs","MSST","Starkville","MS",None,["Mississippi St.","Miss State","Miss. St."]),
 ("boone_county","Missouri","Tigers","MIZ","Columbia","MO","U",["Mizzou"]),
 ("norman","Oklahoma","Sooners","OU","Norman","OK","U",[]),
 ("velvet_ditch","Ole Miss","Rebels","MISS","Oxford","MS","University of Mississippi",["Mississippi"]),
 ("congaree","South Carolina","Gamecocks","SC","Columbia","SC","U",[]),
 ("knoxville","Tennessee","Volunteers","TENN","Knoxville","TN","U",["Vols"]),
 ("austin","Texas","Longhorns","TEX","Austin","TX","University of Texas at Austin",["UT Austin"]),
 ("college_station_am","Texas A&M","Aggies","TAMU","College Station","TX","Texas A&M University",["Texas A and M"]),
 ("west_end","Vanderbilt","Commodores","VAN","Nashville","TN",None,["Vandy"]),
])
conf("big_east", [
 ("fieldhouse","Butler","Bulldogs","BUT","Indianapolis","IN",None,[]),
 ("storrs","UConn","Huskies","CONN","Storrs","CT","University of Connecticut",["Connecticut"]),
 ("river_city_jesuit","Creighton","Bluejays","CREI","Omaha","NE",None,[]),
 ("lincoln_park","DePaul","Blue Demons","DEP","Chicago","IL",None,[]),
 ("hilltop_jesuit","Georgetown","Hoyas","GTWN","Washington","DC",None,[]),
 ("cream_city_jesuit","Marquette","Golden Eagles","MARQ","Milwaukee","WI",None,[]),
 ("smith_hill","Providence","Friars","PROV","Providence","RI","Providence College",[]),
 ("utopia_parkway","St. John's","Red Storm","SJU","Queens","NY","St. John's University",["St. John's (NY)","Saint John's","St. John's NY"]),
 ("south_orange","Seton Hall","Pirates","HALL","South Orange","NJ",None,[]),
 ("main_line","Villanova","Wildcats","VILL","Villanova","PA",None,["Nova"]),
 ("norwood_jesuit","Xavier","Musketeers","XAV","Cincinnati","OH",None,[]),
])
conf("wcc", [
 ("spokane","Gonzaga","Bulldogs","GONZ","Spokane","WA",None,["Zags"]),
 ("westchester_jesuit","Loyola Marymount","Lions","LMU","Los Angeles","CA",None,["Loyola (CA)"]),
 ("stockton","Pacific","Tigers","PAC","Stockton","CA","University of the Pacific",[]),
 ("malibu","Pepperdine","Waves","PEPP","Malibu","CA",None,[]),
 ("rose_city_catholic","Portland","Pilots","PORT","Portland","OR","U",[]),
 ("moraga","Saint Mary's","Gaels","SMC","Moraga","CA","Saint Mary's College of California",["St. Mary's","Saint Mary's (CA)","St. Mary's (CA)"]),
 ("alcala_park","San Diego","Toreros","USD","San Diego","CA","U",[]),
 ("golden_gate","San Francisco","Dons","SF","San Francisco","CA","U",[]),
 ("mission_valley","Santa Clara","Broncos","SCU","Santa Clara","CA",None,[]),
 ("capitol_hill","Seattle U","Redhawks","SEA","Seattle","WA","Seattle University",["Seattle"]),
 ("corvallis_state","Oregon State","Beavers","ORST","Corvallis","OR",None,["Oregon St."]),
 ("pullman_state","Washington State","Cougars","WSU","Pullman","WA",None,["Wazzu","Washington St."]),
])
conf("mwc", [
 ("rampart_air_academy","Air Force","Falcons","AF","USAF Academy","CO","United States Air Force Academy",["USAFA"]),
 ("treasure_valley_state","Boise State","Broncos","BSU","Boise","ID",None,["Boise St."]),
 ("fort_collins_state","Colorado State","Rams","CSU","Fort Collins","CO",None,["Colorado St."]),
 ("san_joaquin_state","Fresno State","Bulldogs","FRES","Fresno","CA","California State University, Fresno",["Fresno St."]),
 ("reno","Nevada","Wolf Pack","NEV","Reno","NV","University of Nevada, Reno",["Nevada-Reno"]),
 ("albuquerque","New Mexico","Lobos","UNM","Albuquerque","NM","U",[]),
 ("montezuma_mesa_state","San Diego State","Aztecs","SDSU","San Diego","CA",None,["San Diego St."]),
 ("silicon_valley_state","San Jose State","Spartans","SJSU","San Jose","CA","San José State University",["San José State","San Jose St."]),
 ("las_vegas","UNLV","Rebels","UNLV","Las Vegas","NV","University of Nevada, Las Vegas",["Nevada-Las Vegas"]),
 ("logan_state","Utah State","Aggies","USU","Logan","UT",None,["Utah St."]),
 ("laramie","Wyoming","Cowboys","WYO","Laramie","WY","U",[]),
 ("valley_of_the_sun","Grand Canyon","Antelopes","GCU","Phoenix","AZ",None,["Lopes"]),
])
conf("wac", [
 ("abilene_plains","Abilene Christian","Wildcats","ACU","Abilene","TX",None,[]),
 ("inland_empire_christian","California Baptist","Lancers","CBU","Riverside","CA",None,["Cal Baptist"]),
 ("cedar_city","Southern Utah","Thunderbirds","SUU","Cedar City","UT",None,[]),
 ("stephenville_state","Tarleton State","Texans","TAR","Stephenville","TX",None,["Tarleton","Tarleton St."]),
 ("mid_cities","UT Arlington","Mavericks","UTA","Arlington","TX","University of Texas at Arlington",["Texas-Arlington","Texas Arlington"]),
 ("st_george_tech","Utah Tech","Trailblazers","UTU","St. George","UT",None,["Dixie State"]),
 ("orem","Utah Valley","Wolverines","UVU","Orem","UT",None,[]),
])
conf("aac", [
 ("crown_city","Charlotte","49ers","CLT","Charlotte","NC","University of North Carolina at Charlotte",["UNC Charlotte"]),
 ("pamlico","East Carolina","Pirates","ECU","Greenville","NC",None,[]),
 ("boca_raton","Florida Atlantic","Owls","FAU","Boca Raton","FL",None,[]),
 ("bluff_city","Memphis","Tigers","MEM","Memphis","TN","U",[]),
 ("denton","North Texas","Mean Green","UNT","Denton","TX","U",[]),
 ("museum_district","Rice","Owls","RICE","Houston","TX",None,[]),
 ("tampa_bay","South Florida","Bulls","USF","Tampa","FL","U",[]),
 ("north_broad","Temple","Owls","TEM","Philadelphia","PA",None,[]),
 ("uptown_new_orleans","Tulane","Green Wave","TULN","New Orleans","LA",None,[]),
 ("oil_capital","Tulsa","Golden Hurricane","TLSA","Tulsa","OK","U",[]),
 ("magic_city","UAB","Blazers","UAB","Birmingham","AL","University of Alabama at Birmingham",["Alabama-Birmingham","Alabama Birmingham"]),
 ("san_antonio","UTSA","Roadrunners","UTSA","San Antonio","TX","University of Texas at San Antonio",["Texas-San Antonio","UT San Antonio"]),
 ("air_capital_state","Wichita State","Shockers","WICH","Wichita","KS",None,["Wichita St."]),
])
conf("a10", [
 ("lake_norman","Davidson","Wildcats","DAV","Davidson","NC","Davidson College",[]),
 ("gem_city","Dayton","Flyers","DAY","Dayton","OH","U",[]),
 ("steel_city_catholic","Duquesne","Dukes","DUQ","Pittsburgh","PA",None,[]),
 ("rose_hill","Fordham","Rams","FOR","Bronx","NY",None,[]),
 ("fairfax","George Mason","Patriots","GMU","Fairfax","VA",None,[]),
 ("foggy_bottom","George Washington","Revolutionaries","GW","Washington","DC",None,["GWU"]),
 ("olney","La Salle","Explorers","LAS","Philadelphia","PA",None,["LaSalle"]),
 ("rogers_park_jesuit","Loyola Chicago","Ramblers","LUC","Chicago","IL","Loyola University Chicago",["Loyola (IL)","Loyola-Chicago","Loyola IL"]),
 ("ocean_state","Rhode Island","Rams","URI","Kingston","RI","U",[]),
 ("james_river","Richmond","Spiders","RICH","Richmond","VA","U",[]),
 ("hawk_hill","Saint Joseph's","Hawks","JOES","Philadelphia","PA","Saint Joseph's University",["St. Joseph's","Saint Joe's","Saint Joseph's (PA)"]),
 ("gateway_jesuit","Saint Louis","Billikens","SLU","St. Louis","MO","Saint Louis University",["St. Louis"]),
 ("allegany_franciscan","St. Bonaventure","Bonnies","SBU","St. Bonaventure","NY","St. Bonaventure University",["Saint Bonaventure"]),
 ("broad_street","VCU","Rams","VCU","Richmond","VA","Virginia Commonwealth University",["Virginia Commonwealth"]),
])
conf("cusa", [
 ("biscayne","FIU","Panthers","FIU","Miami","FL","Florida International University",["Florida International"]),
 ("calhoun_county_state","Jacksonville State","Gamecocks","JVST","Jacksonville","AL",None,["Jax State","Jacksonville St."]),
 ("big_shanty_state","Kennesaw State","Owls","KENN","Kennesaw","GA",None,["Kennesaw St."]),
 ("lynchburg","Liberty","Flames","LIB","Lynchburg","VA",None,[]),
 ("ruston_tech","Louisiana Tech","Bulldogs","LT","Ruston","LA",None,["La. Tech"]),
 ("murfreesboro","Middle Tennessee","Blue Raiders","MTSU","Murfreesboro","TN","Middle Tennessee State University",["Middle Tennessee State","Middle Tenn."]),
 ("las_cruces_state","New Mexico State","Aggies","NMSU","Las Cruces","NM",None,["New Mexico St."]),
 ("piney_woods_state","Sam Houston","Bearkats","SHSU","Huntsville","TX","Sam Houston State University",["Sam Houston State","Sam Houston St."]),
 ("el_paso","UTEP","Miners","UTEP","El Paso","TX","University of Texas at El Paso",["Texas-El Paso"]),
 ("barren_river","Western Kentucky","Hilltoppers","WKU","Bowling Green","KY",None,[]),
 ("first_state","Delaware","Fightin' Blue Hens","DEL","Newark","DE","U",["Blue Hens"]),
 ("ozark_state","Missouri State","Bears","MOST","Springfield","MO",None,["Missouri St."]),
])
conf("sun_belt", [
 ("boone_state","Appalachian State","Mountaineers","APP","Boone","NC",None,["App State","Appalachian St."]),
 ("jonesboro_state","Arkansas State","Red Wolves","ARST","Jonesboro","AR",None,["Arkansas St."]),
 ("grand_strand","Coastal Carolina","Chanticleers","CCU","Conway","SC",None,[]),
 ("statesboro","Georgia Southern","Eagles","GASO","Statesboro","GA",None,[]),
 ("peachtree_state","Georgia State","Panthers","GAST","Atlanta","GA",None,["Georgia St."]),
 ("harrisonburg","James Madison","Dukes","JMU","Harrisonburg","VA",None,[]),
 ("acadiana","Louisiana","Ragin' Cajuns","UL","Lafayette","LA","University of Louisiana at Lafayette",["Louisiana-Lafayette","Louisiana Lafayette","UL Lafayette","ULL"]),
 ("ouachita","Louisiana-Monroe","Warhawks","ULM","Monroe","LA","University of Louisiana at Monroe",["Louisiana Monroe","UL Monroe"]),
 ("huntington","Marshall","Thundering Herd","MRSH","Huntington","WV",None,[]),
 ("elizabeth_river","Old Dominion","Monarchs","ODU","Norfolk","VA",None,[]),
 ("mobile_bay","South Alabama","Jaguars","USA","Mobile","AL","U",[]),
 ("hattiesburg","Southern Miss","Golden Eagles","USM","Hattiesburg","MS","University of Southern Mississippi",["Southern Mississippi"]),
 ("san_marcos_state","Texas State","Bobcats","TXST","San Marcos","TX",None,["Texas St."]),
 ("pike_county","Troy","Trojans","TROY","Troy","AL",None,[]),
])
conf("mac", [
 ("rubber_city","Akron","Zips","AKR","Akron","OH","U",[]),
 ("muncie_state","Ball State","Cardinals","BALL","Muncie","IN",None,["Ball St."]),
 ("black_swamp","Bowling Green","Falcons","BGSU","Bowling Green","OH","Bowling Green State University",["Bowling Green State"]),
 ("queen_city","Buffalo","Bulls","BUFF","Buffalo","NY","University at Buffalo",["UB"]),
 ("chippewa_river","Central Michigan","Chippewas","CMU","Mount Pleasant","MI",None,[]),
 ("ypsilanti","Eastern Michigan","Eagles","EMU","Ypsilanti","MI",None,[]),
 ("portage_state","Kent State","Golden Flashes","KENT","Kent","OH",None,["Kent St."]),
 ("amherst","UMass","Minutemen","MASS","Amherst","MA","University of Massachusetts Amherst",["Massachusetts","UMass Amherst"]),
 ("oxford_hills","Miami (OH)","RedHawks","M-OH","Oxford","OH","Miami University",["Miami OH","Miami (Ohio)","Miami Ohio","Miami-Ohio"]),
 ("dekalb","Northern Illinois","Huskies","NIU","DeKalb","IL",None,[]),
 ("hocking","Ohio","Bobcats","OHIO","Athens","OH","Ohio University",["Ohio U"]),
 ("glass_city","Toledo","Rockets","TOL","Toledo","OH","U",[]),
 ("kalamazoo","Western Michigan","Broncos","WMU","Kalamazoo","MI",None,[]),
])
conf("mvc", [
 ("music_row","Belmont","Bruins","BEL","Nashville","TN",None,[]),
 ("peoria","Bradley","Braves","BRAD","Peoria","IL",None,[]),
 ("des_moines","Drake","Bulldogs","DRKE","Des Moines","IA",None,[]),
 ("pocket_city","Evansville","Purple Aces","EVAN","Evansville","IN","U",[]),
 ("mclean_county_state","Illinois State","Redbirds","ILST","Normal","IL",None,["Illinois St."]),
 ("terre_haute_state","Indiana State","Sycamores","INST","Terre Haute","IN",None,["Indiana St."]),
 ("jackson_purchase_state","Murray State","Racers","MUR","Murray","KY",None,["Murray St."]),
 ("cedar_falls","Northern Iowa","Panthers","UNI","Cedar Falls","IA","U",[]),
 ("carbondale","Southern Illinois","Salukis","SIU","Carbondale","IL","Southern Illinois University Carbondale",[]),
 ("near_west_side","UIC","Flames","UIC","Chicago","IL","University of Illinois Chicago",["Illinois-Chicago","Illinois Chicago"]),
 ("dune_country","Valparaiso","Beacons","VAL","Valparaiso","IN",None,["Valpo"]),
])
conf("horizon", [
 ("forest_city_state","Cleveland State","Vikings","CLEV","Cleveland","OH",None,["Cleveland St."]),
 ("motor_city_jesuit","Detroit Mercy","Titans","DET","Detroit","MI","University of Detroit Mercy",["Detroit"]),
 ("titletown","Green Bay","Phoenix","GB","Green Bay","WI","University of Wisconsin-Green Bay",["UW-Green Bay","Wisconsin-Green Bay"]),
 ("circle_city","IU Indianapolis","Jaguars","IUI","Indianapolis","IN","Indiana University Indianapolis",["IU Indy","IUPUI"]),
 ("brew_city","Milwaukee","Panthers","MILW","Milwaukee","WI","University of Wisconsin-Milwaukee",["UW-Milwaukee","Wisconsin-Milwaukee"]),
 ("highland_heights","Northern Kentucky","Norse","NKU","Highland Heights","KY",None,[]),
 ("great_lakes_north","Oakland","Golden Grizzlies","OAK","Rochester","MI",None,[]),
 ("summit_city","Purdue Fort Wayne","Mastodons","PFW","Fort Wayne","IN","Purdue University Fort Wayne",["Fort Wayne","IPFW"]),
 ("moon_township","Robert Morris","Colonials","RMU","Moon Township","PA",None,[]),
 ("kitty_hawk_state","Wright State","Raiders","WRST","Dayton","OH",None,["Wright St."]),
 ("mahoning_state","Youngstown State","Penguins","YSU","Youngstown","OH",None,["Youngstown St."]),
])
conf("summit", [
 ("mile_high","Denver","Pioneers","DEN","Denver","CO","U",[]),
 ("fountain_city","Kansas City","Roos","KC","Kansas City","MO","University of Missouri-Kansas City",["UMKC","Missouri-Kansas City"]),
 ("grand_forks","North Dakota","Fighting Hawks","UND","Grand Forks","ND","U",[]),
 ("fargo_state","North Dakota State","Bison","NDSU","Fargo","ND",None,["North Dakota St."]),
 ("gateway_city","Omaha","Mavericks","OMA","Omaha","NE","University of Nebraska Omaha",["Nebraska-Omaha","Nebraska Omaha"]),
 ("south_tulsa","Oral Roberts","Golden Eagles","ORU","Tulsa","OK",None,[]),
 ("vermillion","South Dakota","Coyotes","SDAK","Vermillion","SD","U",[]),
 ("brookings_state","South Dakota State","Jackrabbits","SDST","Brookings","SD",None,["South Dakota St."]),
 ("summit_avenue","St. Thomas","Tommies","STMN","St. Paul","MN","University of St. Thomas",["St. Thomas (MN)","Saint Thomas","St. Thomas-Minnesota"]),
])
conf("big_sky", [
 ("cheney","Eastern Washington","Eagles","EWU","Cheney","WA",None,[]),
 ("palouse","Idaho","Vandals","IDHO","Moscow","ID","U",[]),
 ("pocatello_state","Idaho State","Bengals","IDST","Pocatello","ID",None,["Idaho St."]),
 ("missoula","Montana","Grizzlies","MONT","Missoula","MT","U",[]),
 ("bozeman_state","Montana State","Bobcats","MTST","Bozeman","MT",None,["Montana St."]),
 ("flagstaff","Northern Arizona","Lumberjacks","NAU","Flagstaff","AZ",None,[]),
 ("greeley","Northern Colorado","Bears","UNCO","Greeley","CO","U",[]),
 ("rose_city_state","Portland State","Vikings","PRST","Portland","OR",None,["Portland St."]),
 ("gold_rush_state","Sacramento State","Hornets","SAC","Sacramento","CA","California State University, Sacramento",["Sac State","Sacramento St."]),
 ("ogden_state","Weber State","Wildcats","WEB","Ogden","UT",None,["Weber St."]),
])
conf("big_west", [
 ("san_luis_poly","Cal Poly","Mustangs","CP","San Luis Obispo","CA","California Polytechnic State University",["Cal Poly SLO"]),
 ("kern_county","Cal State Bakersfield","Roadrunners","CSUB","Bakersfield","CA","California State University, Bakersfield",["CSU Bakersfield","Bakersfield"]),
 ("orange_grove_state","Cal State Fullerton","Titans","CSUF","Fullerton","CA","California State University, Fullerton",["CSU Fullerton","Fullerton"]),
 ("valley_state","Cal State Northridge","Matadors","CSUN","Northridge","CA","California State University, Northridge",["CSU Northridge","Northridge"]),
 ("honolulu","Hawaii","Rainbow Warriors","HAW","Honolulu","HI","University of Hawaii at Manoa",["Hawai'i"]),
 ("shoreline_state","Long Beach State","Beach","LBSU","Long Beach","CA","California State University, Long Beach",["Long Beach St.","Cal State Long Beach"]),
 ("yolo","UC Davis","Aggies","UCD","Davis","CA","University of California, Davis",["California-Davis"]),
 ("orange_county","UC Irvine","Anteaters","UCI","Irvine","CA","University of California, Irvine",["California-Irvine"]),
 ("citrus_belt","UC Riverside","Highlanders","UCR","Riverside","CA","University of California, Riverside",["California-Riverside"]),
 ("torrey_pines","UC San Diego","Tritons","UCSD","La Jolla","CA","University of California San Diego",["California-San Diego"]),
 ("isla_vista","UC Santa Barbara","Gauchos","UCSB","Santa Barbara","CA","University of California, Santa Barbara",["California-Santa Barbara"]),
])
conf("southland", [
 ("bayou_city_christian","Houston Christian","Huskies","HCU","Houston","TX",None,["Houston Baptist"]),
 ("alamo_heights","Incarnate Word","Cardinals","UIW","San Antonio","TX","University of the Incarnate Word",[]),
 ("spindletop","Lamar","Cardinals","LAM","Beaumont","TX",None,[]),
 ("lake_charles","McNeese","Cowboys","MCN","Lake Charles","LA","McNeese State University",["McNeese State","McNeese St."]),
 ("lakefront","New Orleans","Privateers","UNO","New Orleans","LA","U",[]),
 ("thibodaux","Nicholls","Colonels","NICH","Thibodaux","LA","Nicholls State University",["Nicholls State","Nicholls St."]),
 ("natchitoches_state","Northwestern State","Demons","NWST","Natchitoches","LA","Northwestern State University",["Northwestern St."]),
 ("hammond","Southeastern Louisiana","Lions","SELA","Hammond","LA",None,["SE Louisiana","SELU"]),
 ("sparkling_bay","Texas A&M-Corpus Christi","Islanders","AMCC","Corpus Christi","TX","Texas A&M University-Corpus Christi",["TAMU-CC","A&M-Corpus Christi","Texas A&M Corpus Christi","Corpus Christi"]),
 ("commerce_am","East Texas A&M","Lions","ETAM","Commerce","TX","East Texas A&M University",["Texas A&M-Commerce","A&M-Commerce"]),
 ("nacogdoches","Stephen F. Austin","Lumberjacks","SFA","Nacogdoches","TX","Stephen F. Austin State University",["Stephen F Austin"]),
 ("rio_grande","UT Rio Grande Valley","Vaqueros","UTRGV","Edinburg","TX","University of Texas Rio Grande Valley",["Texas-Rio Grande Valley"]),
])
conf("swac", [
 ("huntsville_am","Alabama A&M","Bulldogs","AAMU","Normal","AL","Alabama A&M University",[]),
 ("montgomery_state","Alabama State","Hornets","ALST","Montgomery","AL",None,["Alabama St."]),
 ("lorman_state","Alcorn State","Braves","ALCN","Lorman","MS",None,["Alcorn","Alcorn St."]),
 ("jefferson_county","Arkansas-Pine Bluff","Golden Lions","UAPB","Pine Bluff","AR","University of Arkansas at Pine Bluff",["Arkansas Pine Bluff"]),
 ("daytona","Bethune-Cookman","Wildcats","BCU","Daytona Beach","FL",None,["Bethune Cookman"]),
 ("tallahassee_am","Florida A&M","Rattlers","FAMU","Tallahassee","FL","Florida A&M University",[]),
 ("lincoln_parish_state","Grambling State","Tigers","GRAM","Grambling","LA",None,["Grambling","Grambling St."]),
 ("pearl_river_state","Jackson State","Tigers","JKST","Jackson","MS",None,["Jackson St."]),
 ("itta_bena_state","Mississippi Valley State","Delta Devils","MVSU","Itta Bena","MS",None,["Mississippi Valley St.","Miss Valley State"]),
 ("waller_county_am","Prairie View A&M","Panthers","PV","Prairie View","TX","Prairie View A&M University",["Prairie View"]),
 ("scotlandville","Southern","Jaguars","SOU","Baton Rouge","LA","Southern University and A&M College",["Southern University","Southern U"]),
 ("third_ward_southern","Texas Southern","Tigers","TXSO","Houston","TX",None,[]),
])
conf("meac", [
 ("west_baltimore_state","Coppin State","Eagles","COPP","Baltimore","MD",None,["Coppin St."]),
 ("dover_state","Delaware State","Hornets","DSU","Dover","DE",None,["Delaware St."]),
 ("shaw","Howard","Bison","HOW","Washington","DC",None,[]),
 ("princess_anne","Maryland Eastern Shore","Hawks","UMES","Princess Anne","MD","University of Maryland Eastern Shore",["Maryland-Eastern Shore"]),
 ("chesapeake_state","Morgan State","Bears","MORG","Baltimore","MD",None,["Morgan St."]),
 ("tidewater_state","Norfolk State","Spartans","NORF","Norfolk","VA",None,["Norfolk St."]),
 ("bull_city_central","North Carolina Central","Eagles","NCCU","Durham","NC",None,["NC Central","N.C. Central"]),
 ("orangeburg_state","South Carolina State","Bulldogs","SCST","Orangeburg","SC",None,["South Carolina St.","SC State"]),
])
conf("ovc", [
 ("embarras_valley","Eastern Illinois","Panthers","EIU","Charleston","IL",None,[]),
 ("st_charles","Lindenwood","Lions","LIN","St. Charles","MO",None,[]),
 ("rock_town","Little Rock","Trojans","LR","Little Rock","AR","University of Arkansas at Little Rock",["UALR","Arkansas-Little Rock"]),
 ("rowan_county_state","Morehead State","Eagles","MORE","Morehead","KY",None,["Morehead St."]),
 ("metro_east","SIU Edwardsville","Cougars","SIUE","Edwardsville","IL","Southern Illinois University Edwardsville",[]),
 ("cape_girardeau_state","Southeast Missouri State","Redhawks","SEMO","Cape Girardeau","MO",None,["Southeast Missouri","SE Missouri State","Southeast Missouri St."]),
 ("ohio_bend","Southern Indiana","Screaming Eagles","USI","Evansville","IN","U",[]),
 ("cumberland_state","Tennessee State","Tigers","TNST","Nashville","TN",None,["Tennessee St."]),
 ("cookeville_tech","Tennessee Tech","Golden Eagles","TNTC","Cookeville","TN","Tennessee Technological University",[]),
 ("weakley_county","UT Martin","Skyhawks","UTM","Martin","TN","University of Tennessee at Martin",["Tennessee-Martin"]),
 ("macomb","Western Illinois","Leathernecks","WIU","Macomb","IL",None,[]),
])
conf("asun", [
 ("clarksville","Austin Peay","Governors","APSU","Clarksville","TN","Austin Peay State University",[]),
 ("falls_city","Bellarmine","Knights","BELL","Louisville","KY",None,[]),
 ("conway","Central Arkansas","Bears","UCA","Conway","AR","U",[]),
 ("bluegrass_eastern","Eastern Kentucky","Colonels","EKU","Richmond","KY",None,[]),
 ("fort_myers_coast","Florida Gulf Coast","Eagles","FGCU","Fort Myers","FL",None,[]),
 ("st_johns_river","Jacksonville","Dolphins","JAX","Jacksonville","FL",None,[]),
 ("nashville_christian","Lipscomb","Bisons","LIP","Nashville","TN",None,[]),
 ("shoals","North Alabama","Lions","UNA","Florence","AL","U",[]),
 ("first_coast","North Florida","Ospreys","UNF","Jacksonville","FL","U",[]),
 ("myers_park","Queens","Royals","QUC","Charlotte","NC","Queens University of Charlotte",["Queens (NC)"]),
 ("deland","Stetson","Hatters","STET","DeLand","FL",None,[]),
 ("carrollton","West Georgia","Wolves","UWG","Carrollton","GA","U",[]),
])
conf("big_south", [
 ("lowcountry_baptist","Charleston Southern","Buccaneers","CHSO","North Charleston","SC",None,[]),
 ("boiling_springs","Gardner-Webb","Runnin' Bulldogs","GWEB","Boiling Springs","NC",None,["Gardner Webb"]),
 ("furniture_city","High Point","Panthers","HPU","High Point","NC",None,[]),
 ("farmville","Longwood","Lancers","LONG","Farmville","VA",None,[]),
 ("clinton","Presbyterian","Blue Hose","PRE","Clinton","SC","Presbyterian College",[]),
 ("new_river_valley","Radford","Highlanders","RAD","Radford","VA",None,[]),
 ("blue_ridge","UNC Asheville","Bulldogs","UNCA","Asheville","NC","University of North Carolina Asheville",["NC-Asheville"]),
 ("spartanburg","USC Upstate","Spartans","UPST","Spartanburg","SC","University of South Carolina Upstate",["South Carolina Upstate","SC Upstate"]),
 ("rock_hill","Winthrop","Eagles","WIN","Rock Hill","SC",None,[]),
])
conf("socon", [
 ("scenic_city","Chattanooga","Mocs","UTC","Chattanooga","TN","University of Tennessee at Chattanooga",["UT Chattanooga","Tennessee-Chattanooga"]),
 ("tri_cities_state","East Tennessee State","Buccaneers","ETSU","Johnson City","TN",None,["East Tennessee St.","East Tenn. St."]),
 ("reedy_river","Furman","Paladins","FUR","Greenville","SC",None,[]),
 ("macon","Mercer","Bears","MER","Macon","GA",None,[]),
 ("homewood","Samford","Bulldogs","SAM","Homewood","AL",None,[]),
 ("charleston_military","The Citadel","Bulldogs","CIT","Charleston","SC","The Citadel, The Military College of South Carolina",["Citadel"]),
 ("gate_city","UNC Greensboro","Spartans","UNCG","Greensboro","NC","University of North Carolina at Greensboro",["NC-Greensboro"]),
 ("shenandoah_military","VMI","Keydets","VMI","Lexington","VA","Virginia Military Institute",["Virginia Military"]),
 ("cullowhee","Western Carolina","Catamounts","WCU","Cullowhee","NC",None,[]),
 ("hub_city","Wofford","Terriers","WOF","Spartanburg","SC","Wofford College",[]),
])
conf("caa", [
 ("buies_creek","Campbell","Fighting Camels","CAM","Buies Creek","NC",None,[]),
 ("palmetto_city","Charleston","Cougars","COFC","Charleston","SC","College of Charleston",["CofC","Charleston (SC)"]),
 ("university_city","Drexel","Dragons","DREX","Philadelphia","PA",None,[]),
 ("old_oak","Elon","Phoenix","ELON","Elon","NC",None,[]),
 ("chesapeake_roads","Hampton","Pirates","HAMP","Hampton","VA",None,[]),
 ("hempstead","Hofstra","Pride","HOF","Hempstead","NY",None,[]),
 ("jersey_shore","Monmouth","Hawks","MONM","West Long Branch","NJ",None,[]),
 ("greensboro_at","North Carolina A&T","Aggies","NCAT","Greensboro","NC","North Carolina A&T State University",["NC A&T","N.C. A&T"]),
 ("huntington_avenue","Northeastern","Huskies","NE","Boston","MA",None,[]),
 ("north_shore","Stony Brook","Seawolves","STBK","Stony Brook","NY",None,[]),
 ("north_baltimore","Towson","Tigers","TOW","Towson","MD",None,[]),
 ("cape_fear","UNC Wilmington","Seahawks","UNCW","Wilmington","NC","University of North Carolina Wilmington",["NC-Wilmington"]),
 ("williamsburg","William & Mary","Tribe","W&M","Williamsburg","VA","College of William & Mary",["William and Mary"]),
])
conf("america_east", [
 ("empire_capital","UAlbany","Great Danes","ALB","Albany","NY","University at Albany",["Albany","Albany (NY)"]),
 ("triple_cities","Binghamton","Bearcats","BING","Vestal","NY",None,[]),
 ("smithfield","Bryant","Bulldogs","BRY","Smithfield","RI",None,[]),
 ("orono","Maine","Black Bears","ME","Orono","ME","U",[]),
 ("great_bay","New Hampshire","Wildcats","UNH","Durham","NH","U",[]),
 ("garden_state_tech","NJIT","Highlanders","NJIT","Newark","NJ","New Jersey Institute of Technology",[]),
 ("mill_city","UMass Lowell","River Hawks","UML","Lowell","MA","University of Massachusetts Lowell",["Massachusetts-Lowell"]),
 ("catonsville","UMBC","Retrievers","UMBC","Baltimore","MD","University of Maryland, Baltimore County",["Maryland-Baltimore County"]),
 ("burlington","Vermont","Catamounts","UVM","Burlington","VT","U",[]),
])
conf("nec", [
 ("new_britain","Central Connecticut","Blue Devils","CCSU","New Britain","CT","Central Connecticut State University",["Central Connecticut State","Central Conn. St."]),
 ("south_side_state","Chicago State","Cougars","CHST","Chicago","IL",None,["Chicago St."]),
 ("meadowlands","Fairleigh Dickinson","Knights","FDU","Teaneck","NJ",None,[]),
 ("salt_city_jesuit","Le Moyne","Dolphins","LEM","Syracuse","NY","Le Moyne College",["LeMoyne"]),
 ("brooklyn","LIU","Sharks","LIU","Brooklyn","NY","Long Island University",["Long Island","LIU Brooklyn"]),
 ("erie","Mercyhurst","Lakers","MERC","Erie","PA",None,[]),
 ("loretto","Saint Francis","Red Flash","SFPA","Loretto","PA","Saint Francis University",["Saint Francis (PA)","St. Francis (PA)","St. Francis PA"]),
 ("easton_hill","Stonehill","Skyhawks","STO","Easton","MA","Stonehill College",[]),
 ("staten_island","Wagner","Seahawks","WAG","Staten Island","NY","Wagner College",[]),
 ("west_haven","New Haven","Chargers","NHVN","West Haven","CT","U",[]),
])
conf("maac", [
 ("lake_erie_jesuit","Canisius","Golden Griffins","CAN","Buffalo","NY",None,[]),
 ("long_island_sound","Fairfield","Stags","FAIR","Fairfield","CT",None,[]),
 ("new_rochelle","Iona","Gaels","IONA","New Rochelle","NY",None,[]),
 ("riverdale","Manhattan","Jaspers","MAN","Bronx","NY","Manhattan University",[]),
 ("poughkeepsie","Marist","Red Foxes","MRST","Poughkeepsie","NY",None,[]),
 ("north_andover","Merrimack","Warriors","MRMK","North Andover","MA","Merrimack College",[]),
 ("emmitsburg_mountain","Mount St. Mary's","Mountaineers","MSM","Emmitsburg","MD","Mount St. Mary's University",["Mount Saint Mary's","Mt. St. Mary's"]),
 ("lewiston_falls","Niagara","Purple Eagles","NIAG","Lewiston","NY",None,[]),
 ("hamden","Quinnipiac","Bobcats","QUIN","Hamden","CT",None,[]),
 ("lawrenceville","Rider","Broncs","RID","Lawrenceville","NJ",None,[]),
 ("pequot","Sacred Heart","Pioneers","SHU","Fairfield","CT",None,[]),
 ("jersey_city","Saint Peter's","Peacocks","SPU","Jersey City","NJ","Saint Peter's University",["St. Peter's"]),
 ("loudonville","Siena","Saints","SIE","Loudonville","NY","Siena University",[]),
])
conf("patriot", [
 ("embassy_row","American","Eagles","AMER","Washington","DC","American University",[]),
 ("hudson_military","Army","Black Knights","ARMY","West Point","NY","United States Military Academy",["Army West Point"]),
 ("back_bay","Boston University","Terriers","BU","Boston","MA","Boston University",[]),
 ("lewisburg","Bucknell","Bison","BUCK","Lewisburg","PA",None,[]),
 ("chenango_valley","Colgate","Raiders","COLG","Hamilton","NY",None,[]),
 ("mount_st_james","Holy Cross","Crusaders","HC","Worcester","MA","College of the Holy Cross",[]),
 ("easton","Lafayette","Leopards","LAF","Easton","PA","Lafayette College",[]),
 ("south_mountain","Lehigh","Mountain Hawks","LEH","Bethlehem","PA",None,[]),
 ("baltimore_jesuit","Loyola Maryland","Greyhounds","L-MD","Baltimore","MD","Loyola University Maryland",["Loyola (MD)","Loyola-Maryland","Loyola MD"]),
 ("severn_naval","Navy","Midshipmen","NAVY","Annapolis","MD","United States Naval Academy",[]),
])
conf("ivy", [
 ("college_hill","Brown","Bears","BRWN","Providence","RI",None,[]),
 ("morningside","Columbia","Lions","CLMB","New York","NY",None,[]),
 ("cayuga","Cornell","Big Red","COR","Ithaca","NY",None,[]),
 ("hanover","Dartmouth","Big Green","DART","Hanover","NH","Dartmouth College",[]),
 ("cambridge","Harvard","Crimson","HARV","Cambridge","MA",None,[]),
 ("west_philadelphia","Penn","Quakers","PENN","Philadelphia","PA","University of Pennsylvania",["Pennsylvania","UPenn"]),
 ("nassau","Princeton","Tigers","PRIN","Princeton","NJ",None,[]),
 ("new_haven_elms","Yale","Bulldogs","YALE","New Haven","CT",None,[]),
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
 "Miami": ["coral_gables","oxford_hills"],
 "Loyola": ["rogers_park_jesuit","baltimore_jesuit","westchester_jesuit"],
 "Carolina": ["chapel_hill","congaree","grand_strand"],
 "UT": ["austin","knoxville","salt_lake"],
 "St. Francis": ["loretto"],  # only one left in D1 since St. Francis Brooklyn dropped
 "Saint Francis": ["loretto"],
 "USC": ["exposition_park","congaree"],
 "UNC": ["chapel_hill"],
 "Texas A&M CC": ["sparkling_bay"],
 "Columbia": ["morningside"],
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
