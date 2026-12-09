CREATE OR REPLACE MODEL soccer_model.win
OPTIONS(model_type='LOGISTIC_REG', input_label_cols=['win'], data_split_method='NO_SPLIT') AS
SELECT venue,recent_win,recent_gf,recent_ga,win FROM soccer_data.matches
WHERE season < (SELECT MAX(season) FROM soccer_data.matches);
