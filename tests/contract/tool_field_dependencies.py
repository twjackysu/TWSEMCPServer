"""Fields that each tool explicitly accesses with .get("field").

Only endpoints where tools hardcode specific field names are listed here.
Endpoints where tools use format_properties_with_values_multiline (dump all
fields generically) are intentionally excluded — they have no hardcoded fields
to break.

Tests use this to check: required fields ⊆ live API response fields.
Extra fields added by TWSE are fine; missing required fields mean a tool is broken.
"""


TOOL_REQUIRED_FIELDS: dict[str, list[str]] = {
    # --- market.py ---
    "/Announcement/BFZFZU_T": ["Code", "Date", "Name"],
    "/announcement/notetrans": ["Code", "Name", "RecentlyMetAttentionSecuritiesCriteria"],
    "/announcement/notice": ["ClosingPrice", "Code", "Date", "Name", "Number", "NumberOfAnnouncement", "PE", "TradingInfoForAttention"],
    "/announcement/punish": ["Code", "Date", "DispositionMeasures", "DispositionPeriod", "Name", "ReasonsOfDisposition"],
    "/exchangeReport/BFI84U": ["Code", "EndDate", "Name", "Reason", "StartDate"],
    "/exchangeReport/BFT41U": ["AskVolume", "BidVolume", "Code", "Name", "TradePrice", "TradeValue", "TradeVolume", "Transaction"],
    "/exchangeReport/MI_INDEX20": ["Change", "ClosingPrice", "Code", "Date", "Dir", "Name", "Rank", "TradeVolume", "Transaction"],
    "/exchangeReport/STOCK_FIRST": ["Code", "Name", "TradeValue", "TradeVolume"],
    "/exchangeReport/TWT53U": ["Code", "Name", "TradePrice", "TradeVolume"],
    "/exchangeReport/TWT84U": ["Code", "Name", "TodayLimitDown", "TodayLimitUp"],
    "/exchangeReport/TWT85U": ["Code", "Name", "PeriodicCallAuctionTrading"],
    "/exchangeReport/TWT88U": ["1stTradingDate", "5thTradingDate", "AccTradingVolume", "BuySell", "Name", "PriceUnderwritten", "SecurCode",
                               "SecurName", "TradingPrice", "TradingVolume"],
    "/exchangeReport/TWTAWU": ["Code", "Name", "TradingHaltDate", "TradingResumptionDate"],
    "/exchangeReport/TWTBAU1": ["Code", "EndDate", "Name", "Reason", "StartDate"],
    "/block/BFIAUU_d": ["Class", "Date", "MarketSharePer", "TradeValue", "TradeVolume", "Type"],
    "/block/BFIAUU_m": ["Class", "MarketSharePer", "Month", "TradeValue", "TradeVolume"],
    "/block/BFIAUU_y": ["MarketSharePer", "Month", "TradeValue", "TradeVolume"],
    "/SBL/TWT96U": ["GRETAIAvailableVolume", "GRETAICode", "TWSEAvailableVolume", "TWSECode"],

    # --- market/indices.py ---
    "/indicesReport/FRMSA": ["Date", "FormosaIndex", "FormosaTotalReturnIndex"],
    "/exchangeReport/MI_INDEX4": ["Change", "Date", "TradeValue"],

    # --- etf/info.py ---
    # get_etf_info 清單補上 SITCA 沒有的期信／外幣級別 ETF 時讀這些欄位；單檔查詢則逐欄全列。
    "/opendata/t187ap47_L": ["基金代號", "基金簡稱", "基金類型", "基金中文名稱", "標的指數/追蹤指數名稱", "成立日期"],

    # --- other.py ---
    "/exchangeReport/BFI61U": ["Code", "Name", "StartingDate"],
    "/holidaySchedule/holidaySchedule": ["Date", "Description", "Name", "Weekday"],

    # --- broker.py ---
    "/opendata/t187ap01": ["合計", "受託買賣", "自行買賣", "職位"],
    "/opendata/t187ap19": ["公司總成交筆數", "成交月份", "成交筆數"],
    "/opendata/t187ap20": ["券商代號", "券商名稱", "借方餘額", "會計科目名稱"],
    "/opendata/t187ap21": ["券商代號", "券商名稱", "本月金額", "會計科目名稱"],
    "/opendata/OpenData_BRK01": ["女性員工人數", "總人數", "男性員工人數", "證券商代號"],
    "/opendata/OpenData_BRK02": ["地址", "電話", "證券商代號", "證券商名稱"],
    "/brokerService/secRegData": ["BrokerageBusinessStartingDate", "Name", "SecuritiesFirmCode", "WealthManagementBusinessStartingDate"],
    "/opendata/t187ap18": ["券商(證券IB)簡稱", "實收資本額（仟元）", "業務種類", "營業處所－承", "營業處所－經", "營業處所－自",
                           "總經理", "證券代號", "負責人", "開業日期", "電話"],

    # --- company/basic_info.py ---
    "/opendata/t187ap08_L": ["全體監察人不足股數", "全體董事不足股數", "公司代號", "公司名稱"],
    "/opendata/t187ap09_L": ["公司名稱", "百分比"],
    # get_company_board_insufficient_shares_consecutive 逐一讀這 11 個月份欄位，只在有值時
    # 印出。欄位被改名時不會顯示 N/A，而是整份名單變空白——看起來像「目前沒有公司持股不足」，
    # 比 N/A 更難察覺，故列入必要欄位。
    "/opendata/t187ap10_L": [
        "連續不足達3個月", "連續不足達4個月", "連續不足達5個月", "連續不足達6個月",
        "連續不足達7個月", "連續不足達8個月", "連續不足達9個月", "連續不足達10個月",
        "連續不足達11個月", "連續不足達12個月", "連續不足逾1年以上",
    ],
    "/opendata/t187ap24_L": ["公司代號", "公司名稱", "經營權異動日期", "經營權異動說明"],
    "/opendata/t187ap25_L": ["公司代號", "公司名稱", "季別", "年度", "營業範圍重大變更說明"],
    "/opendata/t187ap26_L": ["停止買賣開始日", "公司代號", "公司名稱"],
    "/opendata/t187ap27_L": ["公司代號", "公司名稱", "變更交易開始日"],
    "/opendata/t187ap30_L": ["主要現職", "公司代號", "公司名稱", "其他公司職稱", "就任日期", "姓名", "目前兼任其他公司名稱", "職稱"],
    "/opendata/t187ap33_L": ["公司代號", "公司名稱", "董事長是否兼任總經理"],
    "/opendata/t187ap34_L": ["候選人姓名", "候選人類別", "公司代號", "公司名稱", "是否採候選人提名制選任董監事", "是否當選", "是否選任董監事",
                             "董監事選任方式", "股東常(臨時)會日期-常或臨時", "股東常(臨時)會日期-日期"],
    "/opendata/t187ap35_L": ["公司代號", "公司名稱", "召開股東會日期", "提案內容", "股東依公司法第172條之1行使提案權-提案受理期間"],
    "/opendata/t187ap38_L": ["公司代號", "公司名稱"],
    "/opendata/t187ap41_L": ["公司代號", "公司名稱", "是否採電子投票", "股東常(臨時)會", "開會地點", "開會日期"],

    # --- company/listing.py ---
    "/company/applylistingForeign": ["ApplicationDate", "ApprovedDate", "Code", "Company", "ListingDate"],
    # applylistingLocal rows are shifted against their keys; listing.py reads all of these to repair them
    "/company/applylistingLocal": ["Code", "Company", "ApplicationDate", "Chairman", "AmountofCapital ",
                                   "CommitteeDate", "ApprovedDate", "AgreementDate", "ListingDate",
                                   "ApprovedListingDate"],
    "/company/newlisting": ["Code", "Company", "ApprovedListingDate"],
    "/company/suspendListingCsvAndHtml": ["Code", "Company", "DelistingDate"],

    # --- company/financials.py ---
    "/opendata/t187ap17_L": [
        "出表日期", "年度", "季別", "公司代號", "公司名稱",
        "營業收入(百萬元)",
        "毛利率(%)(營業毛利)/(營業收入)",
        "營業利益率(%)(營業利益)/(營業收入)",
        "稅前純益率(%)(稅前純益)/(營業收入)",
        "稅後純益率(%)(稅後純益)/(營業收入)",
    ],

    # --- company/esg.py (specific endpoints with hardcoded fields) ---
    "/opendata/t187ap46_L_15": ["公司代號", "公司名稱", "在人口密集地區的煉油廠數量(座)", "報告年度"],
    "/opendata/t187ap46_L_17": [
        "公司代號", "公司名稱", "報告年度",
        "對促進小型企業及社區發展的貸放件數(件)",
        "對促進小型企業及社區發展的貸放餘額(仟元)",
        "對缺少銀行服務之弱勢族群提供金融教育之參與人數(人)",
    ],
    "/opendata/t187ap46_L_20": ["公司代號", "公司名稱", "因與反競爭行為條例相關的法律訴訟而造成的金錢損失總額(仟元)", "報告年度"],

    # --- trading/warrants.py ---
    # t187ap37_L 只有清單模式的 _format_warrant_summary 硬編欄位；指定 code 時走
    # format_properties_with_values_multiline，不受欄位改名影響。
    # t187ap43_L 兩欄都空白時當作沒有資料，欄位改名會被誤認成沒有資料。
    "/opendata/t187ap43_L": ["人數", "日期"],
    "/opendata/t187ap37_L": ["最後交易日", "最新履約價格(元)/履約指數", "標的證券/指數", "權證代號", "權證簡稱", "權證類型", "類別"],
}
