/**
 * Official Indian Government and Karnataka State Holidays
 * Data sourced from official government notifications for 2026-2027
 */

export type HolidayType = 'national' | 'state' | 'restricted';

export interface Holiday {
  date: string; // ISO format YYYY-MM-DD
  name: string;
  type: HolidayType;
  description?: string;
}

/**
 * National Holidays (Gazetted Holidays - applicable across India)
 */
const NATIONAL_HOLIDAYS_2026: Holiday[] = [
  { date: '2026-01-26', name: 'Republic Day', type: 'national', description: 'National holiday' },
  { date: '2026-08-15', name: 'Independence Day', type: 'national', description: 'National holiday' },
  { date: '2026-10-02', name: 'Gandhi Jayanti', type: 'national', description: 'National holiday' },
];

const NATIONAL_HOLIDAYS_2027: Holiday[] = [
  { date: '2027-01-26', name: 'Republic Day', type: 'national', description: 'National holiday' },
  { date: '2027-08-15', name: 'Independence Day', type: 'national', description: 'National holiday' },
  { date: '2027-10-02', name: 'Gandhi Jayanti', type: 'national', description: 'National holiday' },
];

/**
 * Karnataka State Holidays (General Public Holidays)
 */
const KARNATAKA_HOLIDAYS_2026: Holiday[] = [
  { date: '2026-01-14', name: 'Makara Sankranti', type: 'state', description: 'Harvest festival' },
  { date: '2026-02-15', name: 'Maha Shivaratri', type: 'state', description: 'Hindu festival' },
  { date: '2026-03-20', name: 'Ugadi', type: 'state', description: 'Kannada New Year' },
  { date: '2026-03-21', name: 'Idul Fitr', type: 'state', description: 'Islamic festival' },
  { date: '2026-03-31', name: 'Mahavir Jayanti', type: 'state', description: 'Jain festival' },
  { date: '2026-04-03', name: 'Good Friday', type: 'state', description: 'Christian holiday' },
  { date: '2026-04-14', name: 'Dr. Ambedkar Jayanti', type: 'state', description: 'Birth anniversary' },
  { date: '2026-04-20', name: 'Basava Jayanti', type: 'state', description: 'Birth anniversary' },
  { date: '2026-05-01', name: 'May Day / Labour Day', type: 'state', description: 'Workers day' },
  { date: '2026-05-27', name: 'Bakrid / Eid al-Adha', type: 'state', description: 'Islamic festival' },
  { date: '2026-06-26', name: 'Muharram', type: 'state', description: 'Islamic New Year' },
  { date: '2026-08-26', name: 'Eid-e-Milad', type: 'state', description: 'Prophet\'s birthday' },
  { date: '2026-09-14', name: 'Ganesh Chaturthi', type: 'state', description: 'Hindu festival' },
  { date: '2026-10-10', name: 'Mahalaya Amavasye', type: 'state', description: 'Hindu ritual day' },
  { date: '2026-10-19', name: 'Maha Navami', type: 'state', description: 'Dasara festival' },
  { date: '2026-10-20', name: 'Vijaya Dashami', type: 'state', description: 'Dasara festival' },
  { date: '2026-10-26', name: 'Valmiki Jayanti', type: 'state', description: 'Birth anniversary' },
  { date: '2026-11-01', name: 'Kannada Rajyotsava', type: 'state', description: 'Karnataka Formation Day' },
  { date: '2026-11-08', name: 'Deepavali', type: 'state', description: 'Festival of Lights' },
  { date: '2026-11-09', name: 'Deepavali Holiday', type: 'state', description: 'Festival of Lights' },
  { date: '2026-11-27', name: 'Kanakadasa Jayanti', type: 'state', description: 'Birth anniversary' },
  { date: '2026-12-25', name: 'Christmas Day', type: 'state', description: 'Christian holiday' },
];

const KARNATAKA_HOLIDAYS_2027: Holiday[] = [
  { date: '2027-01-14', name: 'Makara Sankranti', type: 'state', description: 'Harvest festival' },
  { date: '2027-03-06', name: 'Maha Shivaratri', type: 'state', description: 'Hindu festival' },
  { date: '2027-03-09', name: 'Khutba-e-Ramzan', type: 'state', description: 'Start of Ramadan' },
  { date: '2027-03-26', name: 'Good Friday', type: 'state', description: 'Christian holiday' },
  { date: '2027-04-08', name: 'Ugadi', type: 'state', description: 'Kannada New Year' },
  { date: '2027-04-14', name: 'Dr. Ambedkar Jayanti', type: 'state', description: 'Birth anniversary' },
  { date: '2027-04-19', name: 'Mahavir Jayanti', type: 'state', description: 'Jain festival' },
  { date: '2027-05-01', name: 'May Day / Labour Day', type: 'state', description: 'Workers day' },
  { date: '2027-05-09', name: 'Basava Jayanti', type: 'state', description: 'Birth anniversary' },
  { date: '2027-05-17', name: 'Bakrid / Eid al-Adha', type: 'state', description: 'Islamic festival' },
  { date: '2027-06-06', name: 'Muharram', type: 'state', description: 'Islamic New Year' },
  { date: '2027-08-15', name: 'Eid-e-Milad', type: 'state', description: 'Prophet\'s birthday' },
  { date: '2027-09-04', name: 'Ganesh Chaturthi', type: 'state', description: 'Hindu festival' },
  { date: '2027-09-29', name: 'Mahalaya Amavasye', type: 'state', description: 'Hindu ritual day' },
  { date: '2027-10-09', name: 'Maha Navami', type: 'state', description: 'Dasara festival' },
  { date: '2027-10-10', name: 'Vijaya Dashami', type: 'state', description: 'Dasara festival' },
  { date: '2027-10-15', name: 'Valmiki Jayanti', type: 'state', description: 'Birth anniversary' },
  { date: '2027-10-28', name: 'Naraka Chaturdashi', type: 'state', description: 'Day before Deepavali' },
  { date: '2027-10-29', name: 'Deepavali', type: 'state', description: 'Festival of Lights' },
  { date: '2027-11-01', name: 'Kannada Rajyotsava', type: 'state', description: 'Karnataka Formation Day' },
  { date: '2027-11-16', name: 'Kanakadasa Jayanti', type: 'state', description: 'Birth anniversary' },
  { date: '2027-12-25', name: 'Christmas Day', type: 'state', description: 'Christian holiday' },
];

/**
 * Restricted Holidays (Optional holidays - employees can choose from these)
 */
const RESTRICTED_HOLIDAYS_2027: Holiday[] = [
  { date: '2027-01-01', name: 'New Year\'s Day', type: 'restricted', description: 'Optional holiday' },
  { date: '2027-01-15', name: 'Pongal / Makar Sankranti', type: 'restricted', description: 'Optional holiday' },
  { date: '2027-02-06', name: 'Lunar New Year', type: 'restricted', description: 'Optional holiday' },
  // Add more restricted holidays as needed
];

/**
 * Combined holidays map by year
 */
const ALL_HOLIDAYS: Record<number, Holiday[]> = {
  2026: [...NATIONAL_HOLIDAYS_2026, ...KARNATAKA_HOLIDAYS_2026],
  2027: [...NATIONAL_HOLIDAYS_2027, ...KARNATAKA_HOLIDAYS_2027, ...RESTRICTED_HOLIDAYS_2027],
};

/**
 * Check if a date is a holiday
 */
export function isHoliday(dateStr: string): Holiday | undefined {
  const year = new Date(dateStr).getFullYear();
  const holidays = ALL_HOLIDAYS[year] || [];
  return holidays.find(h => h.date === dateStr);
}

/**
 * Get all holidays for a specific year
 */
export function getHolidaysForYear(year: number): Holiday[] {
  return ALL_HOLIDAYS[year] || [];
}

/**
 * Get all holidays in a date range
 */
export function getHolidaysInRange(startDate: string, endDate: string): Holiday[] {
  const start = new Date(startDate);
  const end = new Date(endDate);
  const years = new Set<number>();
  
  for (let d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) {
    years.add(d.getFullYear());
  }
  
  const allHolidays: Holiday[] = [];
  years.forEach(year => {
    const yearHolidays = getHolidaysForYear(year);
    yearHolidays.forEach(h => {
      const hDate = new Date(h.date);
      if (hDate >= start && hDate <= end) {
        allHolidays.push(h);
      }
    });
  });
  
  return allHolidays.sort((a, b) => a.date.localeCompare(b.date));
}

/**
 * Check if a date is a weekend (Saturday or Sunday)
 */
export function isWeekend(dateStr: string): boolean {
  const day = new Date(`${dateStr}T00:00:00Z`).getUTCDay();
  return day === 0 || day === 6;
}

/**
 * Check if a date is a non-working day (weekend or holiday)
 */
export function isNonWorkingDay(dateStr: string): boolean {
  return isWeekend(dateStr) || isHoliday(dateStr) !== undefined;
}
