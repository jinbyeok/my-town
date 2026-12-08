# 원자료 받기 (사용자 PC에서 실행)

에이전트 작업 환경은 국내 공공데이터 서버(브이월드, 국토정보플랫폼, 공공데이터포털, 재난안전데이터 공유플랫폼)에 접속할 수 없습니다.
그래서 원자료는 사용자 PC에서 받아 `data/raw/<지역 ID>/` 아래에 둡니다. 받은 파일은 Git에 올라가지 않고, 해시가 담긴 `manifest.json`만 올라갑니다.

## 1. 브이월드 2D 데이터 (경계·건물·도로·하천)

1. [브이월드](https://www.vworld.kr)에서 로그인한 뒤 인증키를 발급받습니다.
   - 활용 API: **2D 데이터 API**, **WFS API**
   - 서비스 URL: `http://localhost` (개발 단계는 자동 승인)
2. 저장소 루트에서 `.env.example`을 `.env.local`로 복사하고 `VWORLD_KEY`에 인증키를 적습니다.
3. 저장소 루트에서 실행합니다. Node.js 18 이상이 필요합니다.

   ```
   node tools/fetch-vworld.mjs regions/seongnam-bundang-gumi
   ```

   시 전체(법정동 자동 발견)는 시 설정 파일로 한 번에 받습니다. 동마다 `regions/<동>/region.json`을 만들고
   원자료를 받습니다. 이미 오류 없이 받은 동은 건너뛰므로, 중간에 멈추면 같은 명령을 다시 실행하면 됩니다.

   ```
   node tools/fetch-vworld.mjs --city regions/_cities/seongnam.json
   ```

   요청마다 60초 안에 응답이 없으면 끊고 두 번 더 시도합니다(`VWORLD_TIMEOUT_MS`로 조정). 진행 기록은
   `data/raw/_batch/<시 ID>.json`에 남습니다.

   `region.json`에 레이어를 더한 뒤 같은 명령을 다시 실행하면, 빠진 레이어가 있는 동만 다시 받습니다.

   **전국**은 `--national`로 받습니다. 대한민국 전역에서 법정동(약 5,000개)을 찾아 동마다 같은 방식으로 받습니다.
   이미 `regions/`에 있는 동(성남시 등)은 그 ID를 그대로 쓰고, 새 동은 `kr-<시군구 코드>-<영문 동 이름>`
   (예: `kr-11590-noryangjin`)으로 `regions/`에 설정을 만듭니다. 레이어 목록은 구미동 설정을 본뜹니다(`--template`으로 바꿈).

   ```
   node tools/fetch-vworld.mjs --national
   node tools/fetch-vworld.mjs --national --prefix 41   # 법정동 코드 앞자리로 좁히기 (41: 경기도)
   ```

   - 성남시 44개 동이 약 6분, 360 MB였습니다. 전국은 반나절 이상, 수십 GB가 걸릴 수 있으니 디스크 여유를 확인해 주세요.
   - 브이월드 API는 레이어를 범위(BOX)로만 내주므로, 전국 파일 한 개로 받는 방법은 없고 동별로 나눠 받습니다.
   - 동 다섯 개가 연달아 실패하면(일일 요청 한도, 인증키 문제 등) 멈춥니다(`VWORLD_STOP_AFTER`로 조정).
     다음 날 같은 명령을 다시 실행하면 받은 동은 건너뛰고 이어서 받습니다. 진행 기록은 `data/raw/_batch/national.json`.
   - 찾은 법정동 목록은 `data/raw/_batch/national-dongs.geojson`에 남습니다. 지우면 다음 실행에서 다시 찾습니다.

4. `data/raw/seongnam-bundang-gumi/vworld/` 아래에 GeoJSON 파일과 `manifest.json`이 생기면 끝입니다.
   일부 레이어가 실패해도 괜찮습니다. 실패 내용은 `manifest.json`에 남고, 에이전트가 다음 단계에서 레이어를 다시 고릅니다.

이용 조건: 공공데이터포털의 브이월드 2D 데이터 API 항목(국토교통부_2D데이터 API)은 이용허락범위가 "공공저작물 : 출처표시 (제 1유형)"로 등록되어 있습니다(2026-12-05 확인). 화면에 출처(브이월드, 국토교통부)를 표시합니다. 레이어별 원 제공기관 조건은 자료 대장(`registers/data-sources.yaml`)에 따로 남깁니다(DR-07).

## 2. 등고선 (지형, 전국 한 번)

지형은 1/5,000 연속수치지형도 등고선으로 만듭니다(ADR-0007). 전국 파일을 한 번만 받으면 됩니다.

1. [브이월드](https://www.vworld.kr) → 공간정보 다운로드에서 **국토지리정보원 연속수치지형도 등고선**을 찾습니다.
2. 파일 전부(`(연속수치지형도)등고선_001` ~ `_019`, 약 22 GB)와 `연속수치지형도_데이터_설명서.pdf`를 받아
   `data/raw/seongnam-bundang-gumi/_national/ngii-contour/` 아래에 압축을 풉니다. 이 폴더는 Git에 올라가지 않습니다(`data/raw`).
   전국 자료이지만 처음 받은 위치를 그대로 씁니다. 다른 곳에 두려면 제작 명령에 `--contours <폴더>`를 줍니다.
3. 색인은 처음 제작할 때 자동으로 만들어집니다. 미리 만들려면:

   ```
   python -m mytown_pipeline index-contours
   ```

이용 조건: 공공누리 제1유형(출처표시). 내려받기 화면의 이용 조건을 자료 대장(`ngii-contour`)에 확정해 주세요.

## 3. 토지피복지도 (지면 색, 여러 동이 함께 씀, 선택)

산·논밭·초지·공사장 같은 빈 땅의 색을 실제 피복대로 칠합니다(ADR-0008). 없으면 1절에서 받은 브이월드
산림입지도·도시계획 공간시설(공원·녹지·광장)·주차면으로 대신 칠합니다. 이 경우 논밭·나지는 구분되지 않습니다.

1. [환경공간정보서비스](https://aid.mcee.go.kr)에 디지털원패스로 로그인합니다.
2. **자료신청**에서 **세분류 토지피복지도**를 고르고, 제작할 동이 들어가는 도엽(성남시 분당구 일대)을 신청합니다.
   승인되면 **자료신청내역**에서 내려받습니다. 메일로는 보내 주지 않습니다.
3. 압축을 풀어 나온 파일(`.shp` `.shx` `.dbf` `.prj`, 있으면 `.cpg`)을 모두 `data/raw/_shared/me-landcover/`에 넣습니다.
   하위 폴더에 있어도 됩니다. 다른 곳에 두려면 제작 명령에 `--landcover <폴더>`를 줍니다.

내려받기 화면에 적힌 이용 조건(공공누리 유형, 재배포 가능 여부)을 알려 주시면 자료 대장(`me-landcover`)에 확정합니다.
확정 전에는 화면의 출처 표시에 "이용 조건 확인 필요"가 함께 나옵니다.

## 4. 수치표고모델(DEM, 선택)

등고선이 있으면 필요 없습니다. 등고선이 모자란 곳의 보조로만 씁니다.

1. [국토정보플랫폼](https://map.ngii.go.kr)에 로그인합니다.
2. 국토정보맵에서 행정구역 검색으로 **경기도 성남시 분당구**를 고르고 **공개 DEM(수치표고모델)**을 내려받습니다.
3. 압축을 풀어 나온 파일(.img, .tif 등) 전체를 `data/raw/seongnam-bundang-gumi/ngii-dem/`에 넣습니다.

내려받은 화면에 적힌 이용 조건(공공누리 유형)을 함께 알려 주시면 자료 대장에 기록합니다.

## 5. 건축물대장 표제부 (건물 높이·층수·용도, 동마다)

건물 높이를 대장의 높이(m)와 층수로 정합니다(ADR-0009). 없으면 브이월드 층수, 그것도 없으면 1층으로 가정합니다.

1. [공공데이터포털](https://www.data.go.kr)에서 **국토교통부_건축HUB_건축물대장정보 서비스**를 활용신청합니다.
2. 저장소 루트의 `.env.local`에 `DATA_GO_KR_KEY=인증키`를 적습니다(Decoding 키, Encoding 키도 됩니다).
3. 저장소 루트에서 실행합니다. 한 동만 받으려면 `--all` 대신 `regions/<지역 ID>`를 줍니다.

   ```
   node tools/fetch-building-register.mjs --all
   ```

   PowerShell에서 `npm run fetch:register -- --all`로 실행하면 `--`가 사라져 `--all`이 전달되지 않습니다(구미동만 받음).
   서버가 바쁘면(HTTP 503) 최대 5번까지 쉬었다가 다시 시도합니다. 그래도 실패한 동이 있으면 같은 명령을 다시 실행하면
   실패한 동만 다시 받습니다. 이미 받은 동까지 다시 받으려면 `--force`를 붙입니다.

4. `data/raw/<지역 ID>/building-register/` 아래에 `title.json`과 `manifest.json`이 생기면 끝입니다.
   "받은 행 n건이 전체 m건과 다릅니다"가 나오면 같은 명령을 다시 실행해 주세요.

## 6. 가로등·보안등 (재난안전데이터 공유플랫폼, 동별)

가로등·보안등 위치를 행정안전부 재난안전데이터 공유플랫폼의 '공통POI'에서 받습니다(ADR-0016).
공식 명세(자료 상세 [가로등](https://www.safetydata.go.kr/disaster-data/view?dataSn=75)·[보안등](https://www.safetydata.go.kr/disaster-data/view?dataSn=74))의
요청 변수 `emdCd`(읍면동코드)로 **동마다** 받습니다. 동 하나에 몇 번만 호출하므로 하루 한도 안에서 성남시 전체를 받을 수 있습니다.
지도 화면은 이 API를 부르지 않습니다(인증키 보호, SE-05).

1. [재난안전데이터 공유플랫폼](https://www.safetydata.go.kr)에서 두 자료를 각각 이용신청합니다. API 주소는
   `/V2/api/DSSP-IF-00084`(가로등)·`/V2/api/DSSP-IF-00083`(보안등)입니다. 다르면 `.env.local`에
   `SAFETYDATA_STREETLIGHT_API=…`, `SAFETYDATA_SECURITYLIGHT_API=…`로 적습니다.
2. **이용신청의 IP 주소**를 이 PC의 **공인 IP**로 적습니다(포털 FAQ). 공유기·와이파이 환경에서 PC에 보이는 192.168.x.x 같은 주소는
   사설 IP라 안 됩니다. 공인 IP는 검색 포털에서 '내 IP'로 확인합니다. 가정용 회선은 공인 IP가 바뀔 수 있어, 바뀔 때마다 고치거나
   `*.*.*.*`(IP 제한 없음)로 적습니다. IP가 맞지 않으면 받기 도구가 '등록되지 않은 IP'(오류 32)로 멈춥니다.
3. 저장소 루트의 `.env.local`에 인증키를 적습니다. 두 자료의 키가 같으면 `SAFETYDATA_KEY` 하나만 적어도 됩니다.

   ```
   SAFETYDATA_STREETLIGHT_KEY=가로등 인증키
   SAFETYDATA_SECURITYLIGHT_KEY=보안등 인증키
   ```

4. 저장소 루트에서 받을 동을 주고 실행합니다. 지역 ID는 끝부분만 줘도 됩니다(`gumi` → `seongnam-bundang-gumi`).
   법정동 코드는 `regions/<지역 ID>/region.json`의 `code`(8자리)를 씁니다.

   ```
   node tools/fetch-safetydata.mjs --region gumi
   node tools/fetch-safetydata.mjs --region jeongja,sunae,seohyeon
   node tools/fetch-safetydata.mjs --all-regions
   ```

   결과는 `data/raw/_shared/safetydata/<streetlights|securitylights>/emd/<법정동 코드>/`에 쌓입니다. 이미 받은 동은 다시 부르지 않고,
   새로 고치려면 `--restart`를 붙입니다. 응답의 `STDG_EMD_CD`가 요청한 동과 다르면(API가 `emdCd`를 무시하면) 그 자료는 받지 않고
   멈춥니다. **보안등은 API가 동으로 거르지 않아**(2026-12-08 확인) 동을 줘도 전국 950,629건(951쪽)을 받습니다. 하루 호출 한도가
   생각보다 적어(약 120번에서 오류 22) 여러 날 걸립니다 — **날마다 같은 명령을 다시 실행하면 받지 않은 쪽부터 이어 받습니다.**
   보안등은 다 받은 뒤에야 지도에 놓입니다.

5. 제작(`build`)이 받은 묶음을 모아 색인을 먼저 만들고, **자기 동 코드를 받은 동에만** 등을 놓습니다. 색인만 따로 만들려면
   `python -m mytown_pipeline index-safetydata`입니다. 색인을 만들 때 좌표계를 값 범위로 판별하고(경위도·EPSG:3857·EPSG:5179),
   판별하지 못하면 멈춥니다. 그때는 `manifest.json`의 `fields`와 출력된 좌표 예시를 알려 주세요.
   이용허락범위는 공공데이터포털 화면에는 '제한 없음', 재난안전데이터 공유플랫폼 자료 상세에는 '공공누리 제3유형(공공기관 제공 자료)'으로
   적혀 있어 서로 다릅니다. 배포 전에 운영자가 확인해 자료 대장에 기록합니다.

## 7. 버스 정류소 (경기버스정보, 동별)

버스 정류소 위치·이름·정류소번호를 공공데이터포털의 **경기도_정류소 조회**(주변정류소 목록조회)로 받습니다(ADR-0020).
브이월드에는 버스 정류장 레이어가 없습니다. 지도 화면은 이 API를 부르지 않습니다(인증키 보호, SE-05).

1. [공공데이터포털](https://www.data.go.kr/data/15080666/openapi.do)에서 **경기도_정류소 조회**를 활용신청합니다.
2. 저장소 루트의 `.env.local`에 인증키를 적습니다. 공공데이터포털 일반 인증키는 계정에 하나라, 5절의 `DATA_GO_KR_KEY`가
   이미 있으면 따로 적지 않아도 됩니다.

   ```
   DATA_GYEONGGI_BUS_STOP_KEY=인증키
   ```

3. 저장소 루트에서 받을 동을 주고 실행합니다. 동 경계가 필요하므로 1절(브이월드)을 먼저 받은 동만 됩니다.

   ```
   node tools/fetch-gbis.mjs --region gumi
   node tools/fetch-gbis.mjs --region jeongja,sunae,seohyeon
   node tools/fetch-gbis.mjs --all-regions
   ```

   이 API는 좌표 반경 500 m 안의 정류소만 주므로, 지도를 약 550 m 칸으로 나눠 동 경계와 겹치는 칸마다 한 번씩 부릅니다
   (구미동 29번). 칸은 이웃 동이 함께 써서 이미 받은 칸은 다시 부르지 않습니다. 결과는
   `data/raw/_shared/gbis/stations/`(칸 파일 `cells/`, `manifest.json`)에 쌓입니다. 하루 950번에서 멈추고
   (`GBIS_DAILY_LIMIT`로 조정) **다음 날 같은 명령을 다시 실행하면 받지 않은 칸부터 이어 받습니다.** 자료를 새로 고치려면
   `--refresh`를 붙입니다. 하루 호출 한도는 포털 마이페이지의 활용신청 상세에서 확인해 주세요.

4. 제작(`build`)은 **자기 동의 칸을 모두 받은 동에만** 정류소 표지를 놓습니다. 정류소는 없어도 되는 선택 자료라 제작은 멈추지
   않습니다. 정류소 없이 만들려면 `--bus-stops none`을 붙입니다. 원자료에 쉘터·의자 같은 시설 형태가 없어 표지 기둥만 세웁니다.
   이용허락범위는 공공데이터포털 화면에 '제한 없음'으로 적혀 있습니다. 배포 전에 운영자가 확인해 자료 대장(`gg-bus-stations`)에
   기록합니다.
