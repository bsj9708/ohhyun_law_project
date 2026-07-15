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


current_dir = os.path.dirname(os.path.abspath(__file__))
CREDS_FILE = os.path.join(current_dir, 'naver-blog-crawling-239b48d09cf6.json')

scopes = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive'
]

creds = Credentials.from_service_account_file(CREDS_FILE, scopes=scopes)
client = gspread.authorize(creds)

sheet_key = "145LAXuY8mBO1mZS08FWpGgHBBETgXnuV5oYRKEJ24Ss"

sheet_input = client.open_by_key(sheet_key).worksheet("나란,신결 훔치기") # 데이터를 읽어올 탭
sheet_output = client.open_by_key(sheet_key).worksheet("시트15") # 결과를 저장할 탭


# 🔹 2️⃣ 크롬 드라이버 설정
options = webdriver.ChromeOptions()
# options.add_argument("--headless")  # 백그라운드 실행을 원하면 주석 해제
options.add_argument("--no-sandbox")
options.add_argument("--disable-dev-shm-usage")
driver = webdriver.Chrome(options=options)

# 🔹 3️⃣ URL에서 blogId 추출하는 헬퍼 함수
def extract_blog_id(url):
    if "blogId=" in url:
        return url.split("blogId=")[1].split("&")[0]
    
    url = url.split("?")[0] # 쿼리 파라미터 제거
    parts = url.split("naver.com/")
    if len(parts) > 1:
        # blog.naver.com/아이디 형식에서 아이디 추출
        blog_id = parts[1].split("/")[0]
        return blog_id
    return None

# 🔹 4️⃣ 개별 블로그 크롤링 함수
def get_blog_posts(blog_id):
    # 추출한 아이디로 모바일 목록 페이지 URL 생성
    target_url = f"https://m.blog.naver.com/PostList.naver?blogId={blog_id}&tab=1"
    driver.get(target_url)
    time.sleep(2)

    posts = []
    seen = set()
    scroll_count = 0

    while len(posts) < 1000:
        html = driver.page_source
        soup = BeautifulSoup(html, "html.parser")

        cards = []
        for node in soup.find_all(["li", "article", "div"]):
            t = node.find(["strong", "span"], class_=lambda c: c and "title__" in c)
            tm = node.find(["time", "span"], class_=lambda c: c and "time__" in c)
            if t and tm:
                cards.append((t, tm))

        added = 0
        for t, tm in cards:
            title_text = t.get_text(strip=True)
            date_text = tm.get_text(strip=True)

            if any(x in date_text for x in ["영상", "시간", "조회", "좋아요", "댓글"]):
                continue

            key = (title_text, date_text)
            if title_text and date_text and key not in seen:
                posts.append(key)
                seen.add(key)
                added += 1

        if len(posts) >= 1000:
            break

        # 스크롤 다운
        try:
            driver.find_element(By.TAG_NAME, "body").send_keys(Keys.END)
        except Exception:
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        
        time.sleep(2)
        scroll_count += 1

        # 더 이상 수집되는 포스트가 없거나 10번 스크롤 시 종료
        if scroll_count >= 3:
            break

    return posts

# 🔹 5️⃣ 메인 실행: 시트1에서 읽어서 크롤링 후 시트2에 기록
try:
    print("🔍 구글 스프레드시트에서 데이터를 불러옵니다...")
    input_data = sheet_input.get_all_values()
    
    # 시트2에 헤더가 없다면 추가
    if len(sheet_output.get_all_values()) == 0:
        sheet_output.append_row(["블로그 이름", "제목", "게시일"])

    # 첫 번째 줄(헤더)을 제외하고 순회
    for row in input_data[1:]:
        if len(row) < 2:
            continue
            
        blog_name = row[0].strip() # 신결1, 신결2 등
        raw_url = row[1].strip()
        
        if not blog_name or not raw_url:
            continue

        blog_id = extract_blog_id(raw_url)
        if not blog_id:
            print(f"⚠️ {blog_name}의 URL에서 블로그 ID를 찾을 수 없습니다: {raw_url}")
            continue

        print(f"▶️ [{blog_name}] 크롤링 시작 (Blog ID: {blog_id})")
        posts = get_blog_posts(blog_id)
        print(f"   ✅ {len(posts)}개 수집 완료")

        if posts:
            current_blog_results = []
            for title, date_text in posts:
                current_blog_results.append([blog_name, title, date_text])
            
            # 수집된 현재 블로그 데이터 시트에 기록
            sheet_output.append_rows(current_blog_results)
            print(f"   💾 {blog_name} 데이터를 구글 시트에 기록 완료!")
        else:
            print(f"   ⚠️ {blog_name} 수집된 게시글이 없습니다.")
            
        time.sleep(5)

    print("🎉 모든 작업이 성공적으로 완료되었습니다!")

except Exception as e:
    print(f"❌ 실행 중 오류 발생: {e}")
    traceback.print_exc()

finally:
    driver.quit()