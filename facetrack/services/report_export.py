from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell


def attendance_xlsx(rows):
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Lịch sử chấm công")
    sheet.freeze_panes = "A2"
    for column, width in zip("ABCDEFGHI", (16, 28, 14, 18, 18, 18, 16, 16, 42)):
        sheet.column_dimensions[column].width = width
    sheet.append(("Mã nhân viên", "Họ tên", "Ngày (Việt Nam)", "Check-in", "Check-out",
                  "Giờ làm thực tế", "Phút muộn", "Phút về sớm", "Trạng thái"))

    def text_cell(value):
        cell = WriteOnlyCell(sheet, value=value)
        cell.data_type = "s"
        return cell

    def clock_cell(value):
        if not value:
            return None
        cell = WriteOnlyCell(sheet, value=datetime.fromisoformat(value).time())
        cell.number_format = "hh:mm:ss"
        return cell

    for row in rows:
        day = WriteOnlyCell(sheet, value=date.fromisoformat(row["work_date"]))
        day.number_format = "dd/mm/yyyy"
        duration = None
        if row["worked_minutes"] is not None:
            duration = WriteOnlyCell(sheet, value=row["worked_minutes"] / 1440)
            duration.number_format = "[h]:mm"
        sheet.append((text_cell(row["employee_code"]), text_cell(row["employee_name"]), day,
                      clock_cell(row["check_in_local"]), clock_cell(row["check_out_local"]),
                      duration, row["late_minutes"], row["early_minutes"], text_cell(" · ".join(row["labels"]))))
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
