import os
import time
import traceback
import re
import gspread
from google.oauth2.service_account import Credentials
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from bs4 import BeautifulSoup
from datetime import datetime, timedelta

# ==========================================
# 1. 구글 스프레드시트 연동
# ==========================================
current_dir = os.path.dirname(os.path.abspath(__file__))
CREDS_FILE = os.path.join(current_dir, 'google_creds.json')

scopes = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive'
]

creds = Credentials.from_service_account_file(CREDS_FILE, scopes=scopes)
client = gspread.authorize(creds)

sheet_key = "145LAXuY8mBO1mZS08FWpGgHBBETgXnuV5oYRKEJ24Ss"

sheet_input = client.open_by_key(sheet_key).worksheet("나란,신결 훔치기") # 데이터를 읽어올 탭
sheet_output = client.open_by_key(sheet_key).worksheet("TEST") # 결과를 저장할 탭

# ==========================================
# 2. 크롬 드라이버 설정
# ==========================================
options = webdriver.ChromeOptions()
# options.add_argument("--headless")  # 백그라운드 실행을 원하면 주석 해제
options.add_argument("--no-sandbox")
options.add_argument("--disable-dev-shm-usage")
driver = webdriver.Chrome(options=options)

# ==========================================
# 3. 헬퍼 함수
# ==========================================
def extract_blog_id(url):
    """URL에서 blogId를 추출하는 함수"""
    if "blogId=" in url:
        return url.split("blogId=")[1].split("&")[0]
    
    url = url.split("?")[0] # 쿼리 파라미터 제거
    parts = url.split("naver.com/")
    if len(parts) > 1:
        blog_id = parts[1].split("/")[0]
        return blog_id
    return None

def parse_naver_date(date_text):
    """네이버 블로그의 날짜 텍스트를 datetime.date 객체로 변환"""
    today = datetime.now().date()
    
    if "전" in date_text:
        return today
    
    if "어제" in date_text:
        return today - timedelta(days=1)
    
    match = re.search(r'(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.', date_text)
    if match:
        y = int(match.group(1))
        m = int(match.group(2))
        d = int(match.group(3))
        return datetime(y, m, d).date()
    
    return None

# ==========================================
# 4. 개별 블로그 크롤링 함수 (날짜 필터링 적용)
# ==========================================
def get_blog_posts(blog_id, start_date, end_date):
    target_url = f"https://m.blog.naver.com/PostList.naver?blogId={blog_id}&tab=1"
    driver.get(target_url)
    time.sleep(2)

    posts = []
    seen = set()
    scroll_count = 0
    stop_crawling = False 

    while len(posts) < 1000 and not stop_crawling:
        html = driver.page_source
        soup = BeautifulSoup(html, "html.parser")

        cards = []
        for node in soup.find_all(["li", "article", "div"]):
            t = node.find(["strong", "span"], class_=lambda c: c and "title__" in c)
            tm = node.find(["time", "span"], class_=lambda c: c and "time__" in c)
            if t and tm:
                cards.append((t, tm))

        for t, tm in cards:
            title_text = t.get_text(strip=True)
            date_text = tm.get_text(strip=True)

            if any(x in date_text for x in ["영상", "시간", "조회", "좋아요", "댓글"]):
                continue

            parsed_date = parse_naver_date(date_text)
            
            if parsed_date:
                # 지정된 종료일(어제)보다 최신 글이면 패스
                if parsed_date > end_date:
                    continue
                
                # 지정된 시작일보다 오래된 글이면 전체 탐색 중지
                if parsed_date < start_date:
                    stop_crawling = True
                    break
                    
            key = (title_text, date_text)
            if title_text and date_text and key not in seen:
                posts.append(key)
                seen.add(key)

        if stop_crawling or len(posts) >= 1000:
            break

        try:
            driver.find_element(By.TAG_NAME, "body").send_keys(Keys.END)
        except Exception:
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        
        time.sleep(2)
        scroll_count += 1

        if scroll_count >= 10:
            break

    return posts

# ==========================================
# 5. 메인 실행
# ==========================================
try:
    print("🔍 구글 스프레드시트 연동 준비 완료...")
    
    # 💡 1. 날짜 범위 입력받기
    while True:
        date_input = input("\n▶️ 크롤링 시작 날짜를 입력하세요 (예: 2026-07-04): ").strip()
        try:
            start_date = datetime.strptime(date_input, "%Y-%m-%d").date()
            break
        except ValueError:
            print("❌ 날짜 형식이 잘못되었습니다. YYYY-MM-DD 형식으로 다시 입력해주세요.")
            
    end_date = datetime.now().date() - timedelta(days=1)
    
    # 💡 2. 시작 행 번호 입력받기
    row_input = input("▶️ 시작할 행 번호를 입력하세요 (예: 100 / 그냥 엔터 치면 2행부터 시작): ")
    if row_input.strip().isdigit():
        start_row = int(row_input.strip())
    else:
        start_row = 2
        
    print(f"\n✅ 수집 기간: {start_date} ~ {end_date}")
    print(f"✅ 탐색 시작: {start_row}행부터\n" + "-"*40)

    # 시트 데이터 불러오기
    input_data = sheet_input.get_all_values()
    
    if len(sheet_output.get_all_values()) == 0:
        sheet_output.append_row(["블로그 이름", "제목", "게시일"])

    empty_row_count = 0

    # 💡 3. 입력받은 시작 행(start_row)부터 순회
    for idx, row in enumerate(input_data[start_row - 1:], start=start_row):
        
        blog_name = row[0].strip() if len(row) > 0 else ""
        raw_url = row[1].strip() if len(row) > 1 else ""
        
        # 💡 4. 빈 행 스킵 및 종료 조건
        if not blog_name or not raw_url:
            empty_row_count += 1
            print(f" ⏩ {idx}행 패스 (빈 칸 감지 / 연속 {empty_row_count}회)")
            
            if empty_row_count >= 5:
                print("🛑 연속 5번 빈 행이 발견되어 더 이상 데이터가 없는 것으로 판단, 크롤링을 종료합니다.")
                break
            continue
            
        empty_row_count = 0

        blog_id = extract_blog_id(raw_url)
        if not blog_id:
            print(f"⚠️ {idx}행 [{blog_name}]의 URL에서 블로그 ID를 찾을 수 없습니다: {raw_url}")
            continue

        print(f"▶️ {idx}행 [{blog_name}] 크롤링 시작")
        posts = get_blog_posts(blog_id, start_date, end_date)
        print(f"   ✅ 지정 기간 내 {len(posts)}개 수집 완료")

        if posts:
            current_blog_results = []
            for title, date_text in posts:
                current_blog_results.append([blog_name, title, date_text])
            
            sheet_output.append_rows(current_blog_results)
            print(f"   💾 [{blog_name}] 데이터를 구글 시트에 기록 완료!\n")
        else:
            print(f"   ⚠️ [{blog_name}] 지정된 기간에 수집된 게시글이 없습니다.\n")
            
        time.sleep(5)

    print("🎉 모든 작업이 성공적으로 완료되었습니다!")

except Exception as e:
    print(f"❌ 실행 중 오류 발생: {e}")
    traceback.print_exc()

finally:
    driver.quit()