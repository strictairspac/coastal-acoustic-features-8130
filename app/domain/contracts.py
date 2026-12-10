PROFILE = {'title': '回潮声档·沿岸潮音特征兼容',
 'direction': '线上声学特征版次与质量降级',
 'summary': '地方海岸博物馆制作公共潮音展映，从海岸录音库筛选同一频带和潮位的背景音。旧测量采用微帕斯卡与时长，新测量采用帕斯卡与覆盖率；需保留换算依据并把未知测量送回复测。',
 'object': '潮音录音片段及声压单位、频带、有效覆盖和校准特征版本',
 'outcome': '附统一声压级、校准年龄、特征来源及复测解释的展映片段候选',
 'workflow': ['07:50 汇总退潮原始片段。',
              '挑选 50 至 500 Hz 的统一策展频带。',
              '换算微帕声压并检查有效覆盖。',
              '将测量不足的片段回传测量组。',
              '签发重新测量的第二版特征并重新推荐。']}

RECORDS = [{'id': 'AC-501',
  'state': 'available',
  'tide': 'ebb',
  'revision': 1,
  'features': {'schema': 1,
               'unit': 'uPa_rms',
               'rms': 10000,
               'usable_seconds': 450,
               'seconds': 500,
               'band_low_hz': 50,
               'band_high_hz': 500,
               'weighting': 'Z',
               'calibrated_days_ago': 10}},
 {'id': 'AC-502',
  'state': 'available',
  'tide': 'ebb',
  'revision': 1,
  'features': {'schema': 2,
               'unit': 'Pa_rms',
               'rms': 0.1,
               'coverage': 0.3,
               'band_hz': [50, 500],
               'weighting': 'Z',
               'calibrated_days_ago': 5}},
 {'id': 'AC-503',
  'state': 'available',
  'tide': 'flood',
  'revision': 1,
  'features': {'schema': 2,
               'unit': 'Pa_rms',
               'rms': 0.03,
               'coverage': 0.95,
               'band_hz': [50, 500],
               'weighting': 'Z',
               'calibrated_days_ago': 5}},
 {'id': 'AC-504',
  'state': 'available',
  'tide': 'ebb',
  'revision': 1,
  'features': {'schema': 1,
               'unit': 'mV',
               'rms': 10000,
               'usable_seconds': 450,
               'seconds': 500,
               'band_low_hz': 50,
               'band_high_hz': 500,
               'weighting': 'Z',
               'calibrated_days_ago': 10}}]

POLICY = {'required_weighting': 'Z', 'minimum_coverage': 0.8, 'calibration_max_age': 30}

OTHER_POLICY = {'required_weighting': 'Z', 'minimum_coverage': 0.8, 'calibration_max_age': 20}

DEMOS = [({'tide': 'ebb', 'band_hz': [50, 500], 'target_db': 100}, 'AC-501'),
 ({'tide': 'flood', 'band_hz': [50, 500], 'target_db': 100}, 'AC-503'),
 ({'tide': 'slack', 'band_hz': [50, 500], 'target_db': 100}, None)]

COMMANDS = {'publish_feature': '登记有校准出处的新格式测量。', 'hold_recording': '暂缓已发现问题的录音展映。'}


WALKTHROUGH = {'dirty_status': 200, 'dirty_items': 0, 'expected_top': 'AC-502'}
