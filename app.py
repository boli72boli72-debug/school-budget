import streamlit as st
import pandas as pd
from datetime import datetime
import io
import json
import google.generativeai as genai
import firebase_admin
from firebase_admin import credentials
from firebase_admin import firestore
import os

# --- 1. 파이어베이스 클라우드 데이터베이스 초기화 ---
# 폴더 안에 넣어둔 firebase_key.json 열쇠 파일을 찾아서 연결합니다.
KEY_PATH = "firebase_key.json"

if not firebase_admin._apps:
    if os.path.exists(KEY_PATH):
        cred = credentials.Certificate(KEY_PATH)
        firebase_admin.initialize_app(cred)
    else:
        st.error(f"❌ '{KEY_PATH}' 파일이 폴더에 없습니다! 2단계를 다시 확인해주세요.")

# 파이어베이스 데이터베이스 연결 핸들
if firebase_admin._apps:
    db = firestore.client()
else:
    db = None

# --- 사이드바: AI API 키 입력창 ---
st.sidebar.title("🔑 AI 설정")
api_key = st.sidebar.text_input("Gemini API Key를 입력하세요", type="password")
st.sidebar.markdown("[[무료 API Key 발급받기 링크]](https://aistudio.google.com/)")

st.title("🏫 학급운영비 공동 정산 프로그램")

# --- 탭 구성 ---
tab1, tab2 = st.tabs(["🧾 영수증 등록 및 수정", "📊 실시간 내역 조회/다운로드"])

with tab1:
    st.header("영수증 및 거래명세서 업로드")
    uploaded_files = st.file_uploader(
        "영수증 이미지 또는 PDF 파일을 선택하세요. (여러 파일 동시 선택 가능)", 
        type=["png", "jpg", "jpeg", "pdf"],
        accept_multiple_files=True
    )

    if uploaded_files:
        st.success(f"총 {len(uploaded_files)}개의 파일이 대기 중입니다.")
        
        if st.button("AI 일괄 분석 시작"):
            if not api_key:
                st.error("화면 왼쪽 사이드바에 'Gemini API Key'를 입력해주세요!")
            elif db is None:
                st.error("파이어베이스 연결 열쇠 파일이 없어 분석을 시작할 수 없습니다.")
            else:
                st.session_state['multi_temp_data'] = []
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                genai.configure(api_key=api_key)
                model = genai.GenerativeModel('gemini-2.5-flash')
                
                prompt = """
                당신은 학급운영비 정산 전문가입니다. 주어진 파일에서 모든 독립된 거래 내역을 각각 찾아내어 JSON 배열(List) 형식으로만 답하세요.
                형식 예시:
                [
                  {"사용일자": "2026-05-12", "사용업체명": "업체A", "사용금액": 15000, "증빙구분": "카드영수증", "사용내역": "물품 구입"}
                ]
                - 사용일자: YYYY-MM-DD 형식
                - 사용업체명: 상호명
                - 사용금액: 숫자만
                - 증빙구분: "카드영수증", "현금영수증", "간이영수증", "세금계산서", "기타" 중 선택
                - 사용내역: 학급운영 목적에 맞게 자연스럽게 요약
                """
                
                all_extracted_items = []
                for idx, uploaded_file in enumerate(uploaded_files):
                    status_text.text(f"🔄 파일 분석 중 ({idx+1}/{len(uploaded_files)}): {uploaded_file.name}")
                    try:
                        file_data = {"mime_type": uploaded_file.type, "data": uploaded_file.getvalue()}
                        response = model.generate_content([file_data, prompt], generation_config={"response_mime_type": "application/json"})
                        raw_data = json.loads(response.text.strip())
                        
                        if isinstance(raw_data, list):
                            all_extracted_items.extend(raw_data)
                        elif isinstance(raw_data, dict):
                            all_extracted_items.append(raw_data)
                    except Exception as e:
                        st.error(f"'{uploaded_file.name}' 분석 중 오류: {e}")
                    progress_bar.progress((idx + 1) / len(uploaded_files))
                
                status_text.text("✅ 모든 파일 분석 완료!")
                st.session_state['multi_temp_data'] = all_extracted_items

    # --- 누구나 직접 수정하고 검토할 수 있는 편집 폼 ---
    if 'multi_temp_data' in st.session_state and st.session_state['multi_temp_data']:
        st.subheader("📋 AI 추출 결과 확인 및 직접 수정")
        st.write("내용이 잘못 읽혔다면 아래 칸에서 직접 수정한 후 저장하세요.")
        
        # 사용자가 수정할 수 있도록 리스트를 돌며 하나씩 입력창을 만들어줍니다.
        updated_items = []
        
        for i, item in enumerate(st.session_state['multi_temp_data']):
            st.markdown(f"**📍 {i+1}번 영수증 편집**")
            col1, col2, col3 = st.columns(3)
            with col1:
                u_date = st.text_input(f"사용일자", value=item.get("사용일자", ""), key=f"date_{i}")
            with col2:
                u_vendor = st.text_input(f"사용업체명", value=item.get("사용업체명", ""), key=f"vendor_{i}")
            with col3:
                try: amount_val = int(item.get("사용금액", 0))
                except: amount_val = 0
                u_amount = st.number_input(f"사용금액", value=amount_val, step=10, key=f"amount_{i}")
            
            col4, col5 = st.columns([1, 2])
            with col4:
                proof_options = ["카드영수증", "현금영수증", "간이영수증", "세금계산서", "기타"]
                ai_proof = item.get("증빙구분", "카드영수증")
                default_idx = proof_options.index(ai_proof) if ai_proof in proof_options else 0
                u_proof = st.selectbox(f"증빙구분", proof_options, index=default_idx, key=f"proof_{i}")
            with col5:
                u_details = st.text_input(f"사용내역", value=item.get("사용내역", ""), key=f"details_{i}")
            st.divider()
            
            # 수정한 값을 새 리스트에 담기
            updated_items.append({
                "사용일자": u_date,
                "사용업체명": u_vendor,
                "사용금액": u_amount,
                "증빙구분": u_proof,
                "사용내역": u_details,
                "등록시간": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            })
            
        if st.button("인터넷 클라우드(Firebase)에 일괄 저장"):
            if db:
                with st.spinner("클라우드 저장소에 동기화 중..."):
                    for item in updated_items:
                        # 파이어베이스의 'budget_records' 라는 공동 방에 데이터를 하나씩 집어넣습니다.
                        db.collection("budget_records").add(item)
                    st.success(f"🎉 총 {len(updated_items)}건의 데이터가 클라우드에 안전하게 저장되었습니다! 다른 사람도 즉시 볼 수 있습니다.")
                    del st.session_state['multi_temp_data']
                    st.rerun()

with tab2:
    st.header("📊 실시간 클라우드 내역 조회")
    
    col1, col2 = st.columns(2)
    with col1:
        start_date = st.date_input("시작일 선택", datetime.now())
    with col2:
        end_date = st.date_input("종료일 선택", datetime.now())
        
    if st.button("클라우드 데이터 실시간 조회"):
        if db:
            with st.spinner("인터넷에서 최신 데이터를 읽어오는 중..."):
                # 파이어베이스에서 날짜 조건에 맞는 데이터를 실시간으로 긁어옵니다.
                start_str = start_date.strftime("%Y-%m-%d")
                end_str = end_date.strftime("%Y-%m-%d")
                
                docs = db.collection("budget_records")\
                         .where("사용일자", ">=", start_str)\
                         .where("사용일자", "<=", end_str)\
                         .stream()
                
                data_list = []
                for doc in docs:
                    data_list.append(doc.to_dict())
                
                if data_list:
                    df = pd.DataFrame(data_list)
                    # 보기 좋게 열 순서 정렬
                    df = df[["사용일자", "사용업체명", "사용금액", "증빙구분", "사용내역", "등록시간"]]
                    df = df.sort_values(by="사용일자")
                    
                    st.subheader("🌐 전지적 공동 정산 내역 표")
                    st.dataframe(df, use_container_width=True)
                    
                    # 엑셀 다운로드 기능
                    output = io.BytesIO()
                    with pd.ExcelWriter(output, engine='openpyxl') as writer:
                        df.to_excel(writer, index=False, sheet_name='정산내역')
                    processed_data = output.getvalue()
                    
                    st.download_button(
                        label="📁 공동 정산 내역 엑셀 다운로드",
                        data=processed_data,
                        file_name=f"클라우드_학급운영비_{start_str}_{end_str}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                else:
                    st.warning("지정하신 기간에 해당하는 클라우드 데이터가 없습니다.")