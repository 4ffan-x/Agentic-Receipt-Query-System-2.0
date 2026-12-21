# Draft category mapping for approval

The draft classifier assigns each item name to the first category whose keyword appears anywhere in the name, in this order: bakery, drinks, food, retail. Names with no matching keyword are not included in the category totals. Amounts come from `price`, falling back to `itemsubtotal`.

These are the distinct item names assigned by the draft helper:

## Bakery

- `1001-CHOCO BUN`
- `3002-KYOTO CHOCO MOCHI`
- `5001-CORN FLAKES COOKIES`
- `5003-CHOKORETO COOKIES`
- `APPLE CINNAMON PASTRY`
- `BANANA DONUT`
- `CHEESE TART`
- `CHOCO CUS ARD PASTRY`
- `CHOCO PUFF`
- `CHOCOLATE LOG CAKE`
- `COOKIES AND CREAM`
- `CREAMCHEESE BREAD`
- `CUSTARD BRIOCHE`
- `EGG TART`
- `FRANKFRUT SAUSAGE ROLL`
- `IVINERAL WATER (BUNDLING) 5K`
- `PTGS EGGTART`
- `REAL HONEY PANCAKE BREAD`
- `REDBEAN BREAD`
- `ROYAL CHEESE TART`
- `SKEWERED TOFU ROLL`
- `SNOWMAN CAKE CHOCOLATE`
- `STRAWBERRY LOG CAKE`
- `TRAD KY TOAST CARTE`
- `TWIST DONUT`
- `TWIST STRAWBERRY DONUT`
- `[MD] SOFT MORNING ROLL`

## Drinks

- `A.MINERAL GELAS`
- `AIR MINERAL`
- `AVOCADO COFFEE`
- `CAFE LATTE`
- `EARL GREY MILK TEA`
- `HOT CHOCOLATE MARSHMALLO`
- `ICED TEA`
- `KOPI SUSU KAMPUNG.`
- `LEMON TEA (L)`
- `LEMON TEA (L).`
- `LYCHEE/PEACH/LEMON/MANGO`
- `MINERAL WATER`
- `NAGA LYCHEE JUICE`
- `S-BUBBLE MILK TEA`
- `S-CARAMEL MILK TEA`
- `STEAMED RICE`
- `SWEET TEA`
- `TEA`
- `THAI ICED GREEN TEA`
- `THAI ICED TEA`
- `THAI ICED TEA (L)`
- `VIET MILK COFFEE`
- `XXI JAVA TEA (M)`
- `[MD] SOFT STEAMED CHEESEC`
- `[MD] SOFT STEAMED CHOCOCA`

## Food

- `(TA) BIHUN GORENG SEAFOOD`
- `(TA) KWETIAW SEAFOOD SIRAM`
- `(TA) NASI GORENG`
- `(TA) NASI GRG TERI MEDAN`
- `ADD CHICKEN BOX`
- `ASH CHICK SAMBAL MATAH`
- `AYAM POP`
- `BAKERY ANEKA SISIR BANANA,PIZZA,YOKO,MAR MER,DAGING,ABON,KEJU,COKELAT,DLL`
- `BASO KUAH`
- `BASO TAHU`
- `BBQ CHICKEN`
- `BIHUN GORENG JJ`
- `BUMBU KALDU AYAM 1`
- `CB/P BLACK PEPP BEEF`
- `CHICKEN BAKED RICE`
- `CHICKEN CESAR SALAD`
- `CHICKEN HCC. 1PCS`
- `CHICKEN MARYLAND`
- `CHILI PEPPER CROQUETTE`
- `CREAMY BEEF CLS FTC`
- `DF FISH FILLET GARLC`
- `FISH N CHIPS`
- `GARLIC PEPPER BEEF`
- `HOTPLATE TAHU`
- `KITSUNE UDON (KIDS)`
- `MUSHROOM SOUP`
- `NASI CAP CAY PORSI B ESAR`
- `NASI GOR SFD TLR`
- `NASI PUTIH`
- `NASI TAMBAH`
- `NEW ORIENTAL CHK RICE`
- `PECEL KOMPLIT + NASI`
- `PKT AYAM`
- `POTATO PEPPER BAGEL`
- `RED CURRY BEEF`
- `RICE CASE 7L W/CUP`
- `SALMON PESTO`
- `SAMBAL GABUS ASIN CB`
- `SAPO TH SEAFOOD`
- `SKEWERED SHUMAI`
- `SOTO KUDUS`
- `SUPERICE CAUBURRY`
- `TAHU GORENG`
- `TAHU ISI`
- `UDANG RE`
- `UDANG TELUR ASIN - REGULAR`
- `XXL CRISPY CHICKEN`
- `Y.BASO PROM`

## Retail

- `- TICKET CP`
- `-TICKET CP`
- `6001-PLASTIC BAG SMALL`
- `6002-PLASTIC BAG MEDIUM`
- `BLUS WANITA`
- `KUPON 15`
- `KUPON 3`
- `LUNCH BOX 3P SET W/BLACK BAG & SP OON`
- `LUNCH BOX 3P SET W/RED BAG & SP00 N.`
- `PLASTIC BAG RED CENTRAL SI`
- `SHOPPING BAG`

## Potentially incorrect matches to review

- `STEAMED RICE` and the two `[MD] SOFT STEAMED ...` names are classified as drinks because `tea` occurs inside `steamed`.
- `IVINERAL WATER (BUNDLING) 5K` is classified as bakery because `bun` occurs inside `bundling`; bakery is checked before drinks.
- `SKEWERED TOFU ROLL` is classified as bakery because its name contains `roll`.
- `POTATO PEPPER BAGEL` is classified as food because `pepper` matches before any bakery category could apply.
- `BAKERY ANEKA SISIR BANANA,PIZZA,YOKO,MAR MER,DAGING,ABON,KEJU,COKELAT,DLL` is classified as food because its combined name contains `pizza`.

This report documents the current heuristic output only; it does not change `eval/golden.jsonl` or claim these assignments are correct.
