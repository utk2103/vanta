import MediaView from './MediaView';

export default function MediaPage({ params }: { params: { id: string } }) {
  return <MediaView id={Number(params.id)} />;
}
