import pandas as pd

from billaverage_monthly_utils import build_monthly_bill_schedule, build_bill_calendar


def main():
    df = pd.DataFrame(
        {
            'Date': ['2025-01-15', '2025-02-14', '2025-03-15', '2025-01-05', '2025-02-05'],
            'Name': ['Spectrum', 'Spectrum', 'Spectrum', 'US Foods', 'US Foods'],
            'Debit': [120.0, 125.0, 119.0, 400.0, 420.0],
            'Num': ['1001', '1002', '1003', '1004', '1005'],
            'Type': ['Bill', 'Bill', 'Bill', 'Bill', 'Bill'],
        }
    )

    result = build_monthly_bill_schedule(df)
    assert not result.empty, 'Expected monthly bill schedule rows'

    calendar_df = build_bill_calendar(result, 2025, 4)
    assert not calendar_df.empty, 'Expected calendar grid rows'
    assert calendar_df.astype(str).apply(lambda col: col.str.contains('Spectrum', na=False)).any().any(), calendar_df.to_dict()

    spectrum = result[result['Name'] == 'Spectrum'].iloc[0]
    assert int(spectrum['Typical Bill Day']) == 15, spectrum.to_dict()
    assert spectrum['Estimated Next Bill Date'] == '2025-04-15', spectrum.to_dict()
    assert spectrum['Frequency'] == 'Monthly', spectrum.to_dict()

    summary_sheets = {
        'Services': pd.DataFrame(
            {
                'Name': ['ADT Security Service', 'Dowell Pest Control'],
                'Start Date': ['2025-03-27', '2025-01-27'],
                'End Date': ['2025-11-25', '2025-12-05'],
                'Months Paid': [9, 12],
                'Total Paid': [785.33, 1756.25],
                'Average Paid': [87.26, 146.35],
                'Average Per Check': [196.33, 146.35],
                'Highest Bill': [198.53, 565.50],
                'Lowest Bill': [195.60, 0.0],
                'Checks Written': [4, 12],
                'Recurring': [True, True],
                'Type': ['Service', 'Service'],
            }
        )
    }

    summary_result = build_monthly_bill_schedule(summary_sheets)
    assert not summary_result.empty, 'Expected schedule rows from yearly summary workbook'
    adt = summary_result[summary_result['Name'] == 'ADT Security Service'].iloc[0]
    assert adt['Estimated Next Bill Date'] == '2025-12-25', adt.to_dict()
    assert adt['Frequency'] == 'Monthly', adt.to_dict()

    print('PASS: monthly bill dates computed correctly')


if __name__ == '__main__':
    main()
