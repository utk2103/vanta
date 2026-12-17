import CompareView from './CompareView';

export default function ComparePage({ searchParams }: { searchParams: { a?: string; b?: string } }) {
  return (
    <>
      <h1 className="h1">Compare</h1>
      <CompareView initialA={searchParams.a ? Number(searchParams.a) : null} initialB={searchParams.b ? Number(searchParams.b) : null} />
    </>
  );
}
